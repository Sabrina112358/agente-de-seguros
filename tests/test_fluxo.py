"""Testes sem chamar o modelo: ferramentas direto + loop do agente com modelo simulado.
Rodar: python -m unittest -v"""
import json
import unittest

from agente.agente import criar_agente
from agente.ferramentas import criar_executor, definicoes
from agente.store import carregar

STORE = carregar()


def nova():
    return {"id": "t", "parceiro": "parceiro_demo", "canal": "plugin", "status": "em_andamento", "produto": None, "plano": None,
            "dados": {}, "proposta": None, "apolice": None, "mensagens": [], "eventos": [], "log": [], "ui": []}


def roteiro(respostas, chamadas=None):
    def chat(messages, tools=None):
        if chamadas is not None:
            chamadas.append({"messages": list(messages), "tools": tools})
        return respostas.pop(0)
    return chat


class Ferramentas(unittest.TestCase):
    def setUp(self):
        self.ex, self.s = criar_executor(STORE), nova()

    def test_de_para_preco_oficial(self):
        self.ex(self.s, "selecionar_produto", {"produto": "bem_estar"})
        self.assertEqual(self.ex(self.s, "selecionar_plano", {"plano": "ampliado"})["preco"], "R$ 36,58/mês")
        self.assertIn("erro", self.ex(self.s, "selecionar_plano", {"plano": "premium"}))

    def test_idade_bloqueia(self):
        self.ex(self.s, "selecionar_produto", {"produto": "bem_estar"})
        self.assertTrue(self.ex(self.s, "registrar_dado", {"campo": "data_nascimento", "valor": "01/01/1940"})["inelegivel"])
        self.assertIn("erro", self.ex(self.s, "registrar_dado", {"campo": "nome", "valor": "Ana Souza"}))

    def test_dependentes_so_no_ampliado(self):
        self.ex(self.s, "selecionar_produto", {"produto": "bem_estar"})
        self.ex(self.s, "selecionar_plano", {"plano": "unico"})
        r = self.ex(self.s, "registrar_dado", {"campo": "declaracao_saude", "valor": "sim"})
        self.assertFalse(any(p["campo"] == "dependentes" for p in r["pendentes"]))
        r = self.ex(self.s, "selecionar_plano", {"plano": "ampliado"})
        self.assertTrue(any(p["campo"] == "dependentes" for p in r["pendentes"]))

    def test_validacoes(self):
        self.ex(self.s, "selecionar_produto", {"produto": "casa_protegida"})
        self.assertEqual(self.ex(self.s, "registrar_dado", {"campo": "cpf", "valor": "123.456.789-00"})["erro"], "CPF inválido")
        self.assertTrue(self.ex(self.s, "registrar_dado", {"campo": "cpf", "valor": "529.982.247-25"})["ok"])
        self.assertIn("erro", self.ex(self.s, "registrar_dado", {"campo": "cep_imovel", "valor": "123"}))
        self.assertIn("erro", self.ex(self.s, "registrar_dado", {"campo": "email", "valor": "ana@"}))

    def test_proposta_e_emissao(self):
        ex, s = self.ex, self.s
        ex(s, "selecionar_produto", {"produto": "casa_protegida"})
        ex(s, "selecionar_plano", {"plano": "12m"})
        self.assertIn("erro", ex(s, "gerar_proposta", {}))
        for c, v in [("imovel_alvenaria", "sim"), ("residencia_fixa", "sim"), ("uso_residencial", "sim"), ("nome", "Ana Souza"),
                     ("cpf", "52998224725"), ("email", "ana@ex.com"), ("cep_imovel", "01310100"), ("numero_complemento", "100 ap 2")]:
            ex(s, "registrar_dado", {"campo": c, "valor": v})
        self.assertEqual(ex(s, "gerar_proposta", {})["proposta"]["preco"], "12x de R$ 20,75")
        s["ultima_mensagem_cliente"] = "hmm, deixa eu pensar"
        self.assertIn("erro", ex(s, "emitir_apolice", {"forma_pagamento": "pix"}))
        s["ultima_mensagem_cliente"] = "Sim, confirmo"
        self.assertTrue(ex(s, "emitir_apolice", {"forma_pagamento": "pix"})["certificado"].startswith("CDF-"))
        self.assertEqual(s["dados"]["cep_imovel"], "01310-100")
        self.assertEqual(s["eventos"][-1]["cpf_mascarado"], "529******25")

    def test_busca_cg_e_descricao(self):
        r = self.ex(self.s, "buscar_documentos", {"produto": "bem_estar", "pergunta": "qual a carência para morte natural"})
        self.assertTrue(any("CARÊNCIA" in t["secao"] for t in r["trechos"]), [t["secao"] for t in r["trechos"]])
        r = self.ex(self.s, "buscar_documentos", {"produto": "bem_estar", "pergunta": "tem telemedicina?"})
        self.assertEqual(r["trechos"][0]["fonte"], "descricao_comercial")
        r = self.ex(self.s, "buscar_documentos", {"produto": "casa_protegida", "pergunta": "o que não está coberto no vendaval"})
        self.assertTrue(any("Vendaval" in t["secao"] for t in r["trechos"]), [t["secao"] for t in r["trechos"]])

    def test_schemas(self):
        for t in definicoes(STORE):
            self.assertFalse(t["input_schema"]["additionalProperties"])
            self.assertEqual(sorted(t["input_schema"]["required"]), sorted(t["input_schema"]["properties"]))


class Loop(unittest.TestCase):
    def test_nativo(self):
        chamadas, s = [], nova()
        responder = criar_agente(STORE, modo="native", chat=roteiro([
            {"content": "", "tool_calls": [{"id": "a", "type": "function", "function": {"name": "selecionar_produto", "arguments": '{"produto":"casa_protegida"}'}}]},
            {"content": "Vamos lá!", "tool_calls": [{"id": "b", "type": "function", "function": {"name": "listar_ofertas", "arguments": {"produto": "casa_protegida"}}}]},
            {"content": "Escolha um plano:", "tool_calls": []},
        ], chamadas))
        r = responder(s, "quero proteger minha casa")
        self.assertEqual(r["textos"], ["Vamos lá!", "Escolha um plano:"])
        self.assertEqual(r["ui"][0]["tipo"], "planos")
        self.assertEqual(r["estado"]["produto"], "casa_protegida")
        self.assertEqual(chamadas[0]["messages"][0]["role"], "system")
        self.assertEqual(len(chamadas[0]["tools"]), len(definicoes(STORE)))
        self.assertEqual(s["mensagens"][2]["role"], "tool")
        json.dumps(r)  # resposta serializável

    def test_args_invalidos_nao_executam(self):
        s = nova()
        responder = criar_agente(STORE, modo="native", chat=roteiro([
            {"content": "", "tool_calls": [{"id": "a", "type": "function", "function": {"name": "selecionar_produto", "arguments": '{"produto":"auto"}'}}]},
            {"content": "", "tool_calls": [{"id": "b", "type": "function", "function": {"name": "inventada", "arguments": "{}"}}]},
            {"content": "Temos residencial e vida.", "tool_calls": []},
        ]))
        responder(s, "quero seguro de carro")
        self.assertIsNone(s["produto"])
        self.assertIn("deve ser um de", s["log"][0]["saida"]["erro"])
        self.assertIn("desconhecida", s["log"][1]["saida"]["erro"])

    def test_modo_prompt(self):
        chamadas, s = [], nova()
        responder = criar_agente(STORE, modo="prompt", chat=roteiro([
            {"content": '```json\n{"ferramenta": "selecionar_produto", "argumentos": {"produto": "bem_estar"}}\n```', "tool_calls": []},
            {"content": "Ótimo! Qual sua data de nascimento?", "tool_calls": []},
        ], chamadas))
        r = responder(s, "quero o bem-estar")
        self.assertEqual(s["produto"], "bem_estar")
        self.assertIsNone(chamadas[0]["tools"])
        self.assertIn("Ferramentas disponíveis", chamadas[0]["messages"][0]["content"])
        self.assertEqual(r["textos"], ["Ótimo! Qual sua data de nascimento?"])


if __name__ == "__main__":
    unittest.main()
