"""Testes da conexão com o modelo e das mensagens de erro, sem rede nem mlflow instalado."""
import os
import sys
import types
import unittest
import urllib.error
from unittest import mock

import app as api
from agente import llm


class ErroHTTP(Exception):
    def __init__(self, status):
        super().__init__(f"{status} Client Error: http://interno/endpoints/x")
        self.response = types.SimpleNamespace(status_code=status)


class GatewayDomino(unittest.TestCase):
    def test_chamada_e_resposta(self):
        cliente = mock.Mock()
        cliente.predict.return_value = {"choices": [{"message": {"role": "assistant", "content": "Oi", "tool_calls": None}}]}
        dep = types.ModuleType("mlflow.deployments")
        dep.get_deploy_client = mock.Mock(return_value=cliente)
        msgs = [{"role": "user", "content": "oi"}]
        with mock.patch.dict(sys.modules, {"mlflow": types.ModuleType("mlflow"), "mlflow.deployments": dep}), \
                mock.patch.dict(os.environ, {"DOMINO_MLFLOW_DEPLOYMENTS": "http://gw"}), \
                mock.patch.dict(llm.CONFIG, {"backend": "domino", "model": "meu-endpoint"}):
            self.assertEqual(llm.chat(msgs), {"content": "Oi", "tool_calls": []})
        dep.get_deploy_client.assert_called_once_with("http://gw")
        # o gateway recusa "model" no corpo: o endpoint já define o modelo
        cliente.predict.assert_called_once_with(endpoint="meu-endpoint", inputs={"messages": msgs, "temperature": llm.CONFIG["temperature"]})


class MensagensDeErro(unittest.TestCase):
    def enviar(self, falha):
        c = api.app.test_client()
        sid = c.post("/v1/parceiros/parceiro_demo/sessoes", json={}).json["id"]
        with mock.patch.object(api, "responder", side_effect=falha), self.assertLogs(api.app.logger, "ERROR") as log:
            r = c.post(f"/v1/sessoes/{sid}/mensagens", json={"texto": "oi"})
        return r, "\n".join(log.output)

    def test_erro_tecnico_fica_no_log(self):
        r, log = self.enviar(KeyError("cloices"))
        self.assertEqual(r.status_code, 502)
        self.assertEqual(list(r.json), ["erro"])
        self.assertNotIn("cloices", r.get_data(as_text=True))
        self.assertIn("cloices", log)

    def test_cota_excedida(self):
        openai = RuntimeError("LLM 429")
        openai.__cause__ = urllib.error.HTTPError("http://x", 429, "", None, None)
        for falha in (ErroHTTP(429), openai):
            r, _ = self.enviar(falha)
            self.assertEqual(r.status_code, 503)
            self.assertIn("Aguarde um minuto", r.json["erro"])
        self.assertEqual(self.enviar(ErroHTTP(500))[0].status_code, 502)


if __name__ == "__main__":
    unittest.main()
