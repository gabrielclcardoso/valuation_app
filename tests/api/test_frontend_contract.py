"""Testes de contrato entre o frontend Alpine.js/templates e a API FastAPI SSOT."""

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jose import jwt

from main import app
from security import ALGORITHM, SECRET_KEY, get_current_user_id

ROOT = Path(__file__).resolve().parents[2]
CALC_JS = ROOT / "frontend" / "static" / "calculator.js"
TEMPLATES_DIR = ROOT / "frontend" / "templates"


def _run_node_harness(script_body: str) -> dict:
    """Executa script JS em Node carregando calculator.js via vm com mock mínimo do Alpine."""
    harness = f"""
const fs = require('fs');
const vm = require('vm');

const code = fs.readFileSync({json.dumps(str(CALC_JS))}, 'utf8');
let alpineFactory = null;
let alpineInitCb = null;

const context = {{
  console,
  setTimeout,
  clearTimeout,
  queueMicrotask,
  Intl,
  AbortController,
  JSON,
  Math,
  Number,
  Boolean,
  Array,
  Object,
  String,
  Date,
  Set,
  Promise,
  encodeURIComponent,
  alert: (msg) => {{ context.__alerts.push(msg); }},
  confirm: () => true,
  fetch: async () => ({{ ok: true, json: async () => ({{}}) }}),
  window: {{ location: {{ href: '/' }} }},
  document: {{
    addEventListener: (evt, cb) => {{
      if (evt === 'alpine:init') alpineInitCb = cb;
    }},
  }},
  Alpine: {{
    data: (name, factory) => {{
      if (name === 'valuationApp') alpineFactory = factory;
    }},
  }},
  __alerts: [],
}};

vm.runInNewContext(code, context, {{ filename: 'calculator.js' }});
if (!alpineInitCb) throw new Error('alpine:init listener not registered');
alpineInitCb();
if (!alpineFactory) throw new Error('Alpine.data("valuationApp") not registered');

function makeComponent() {{
  const watchers = {{}};
  const comp = alpineFactory();
  comp.$watch = (prop, fn) => {{ watchers[prop] = fn; }};
  comp.__triggerWatch = (prop, val) => {{
    if (watchers[prop]) watchers[prop](val);
  }};
  comp.__alerts = context.__alerts;
  return comp;
}}

(async () => {{
  {script_body}
}})().catch((err) => {{
  console.error(err);
  process.exit(1);
}});
"""
    proc = subprocess.run(
        ["node", "-e", harness],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node harness failed (rc={proc.returncode}):\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )
    return json.loads(proc.stdout.strip())


@pytest.fixture
def auth_client():
    app.dependency_overrides[get_current_user_id] = lambda: 1
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


class TestJavaScriptSyntaxAndPurity:
    def test_calculator_js_passes_node_syntax_check(self):
        proc = subprocess.run(
            ["node", "--check", str(CALC_JS)],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        assert proc.returncode == 0, proc.stderr

    def test_no_client_side_valuation_math_or_legacy_freeze_flags(self):
        js_text = CALC_JS.read_text(encoding="utf-8")

        forbidden_tokens = [
            "get resultados(",
            "importedPrecoJusto",
            "importedPrecoTeto",
            "parametrosModificados",
            "gerarDetalhesParaSalvar",
            "restaurarParametrosDoModelo",
            "detalhesValuation",
            "data.precoJusto",
            "data.anosProjecao",
            "data.fclf_inicial",
            "data.taxasCrescimento",
            "data.crescPerp",
            "data.dividaLiquida",
            "data.numAcoes",
            "data.margemSeguranca",
        ]
        for token in forbidden_tokens:
            assert token not in js_text, f"Símbolo legado proibido encontrado em calculator.js: {token}"

        required_tokens = [
            "buildCalculationRequest(",
            "scheduleRecalculate(",
            "recalculate(",
            "hydrateFromValuationResult(",
            "importarJSON(",
            "salvarValuation(",
            "carregarValuationFormulario(",
            "autoRouteTicker(",
            "AbortController",
            "/api/calculate",
        ]
        for token in required_tokens:
            assert token in js_text, f"Método/contrato obrigatório ausente em calculator.js: {token}"


class TestTemplateRenderingAndBindings:
    def test_root_unauthenticated_and_authenticated_templates(self):
        app.dependency_overrides.clear()
        with TestClient(app) as client:
            resp_unauth = client.get("/")
            assert resp_unauth.status_code == 200
            assert "Entrar" in resp_unauth.text or "login" in resp_unauth.text.lower()

            token = jwt.encode({"sub": "1"}, SECRET_KEY, algorithm=ALGORITHM)
            client.cookies.set("access_token", f"Bearer {token}")
            resp_auth = client.get("/")
            assert resp_auth.status_code == 200
            html = resp_auth.text

            # Cache-busting script e ausência de globais obsoletos
            assert "/static/calculator.js?v=4.0.0" in html
            assert "window.modeloAtual" not in html
            assert "window.detalhesValuation" not in html

            # Tab calc: erro e save desabilitado durante cálculo/erro
            assert "erroCalculo" in html
            assert "salvando || calculando || !resultado || erroCalculo" in html

            # Inputs obrigatórios
            for binding in [
                "scheduleRecalculate()",
                "dcfInputMode",
                "fluxosExplicitos",
                "passivosContingentes",
                "pctContingenciaDedutivel",
                "passivosRegulatorios",
                "outrosPassivos",
                "prazoConcessaoAnos",
                "rabIndenizavelMi",
                "alavancagemOtimaPct",
                "dpaProjetado",
                "pctJcp",
                "ntnb",
                "tipoInstituicao",
                "useMultistageDdm",
                "part.quantidade_acoes",
                "part.dpa_esperado",
                "ganhosFloat",
                "despesasJurosFixa",
            ]:
                assert binding in html, f"Binding esperado ausente no HTML renderizado: {binding}"

            # Results: renderiza exclusivamente de `resultado` e formata projeções por unidade do modelo
            assert 'x-if="!ocultarResultados && resultado"' in html
            assert "formatMoney(p.fluxo_projetado)" in html
            assert "formatNum(p.fluxo_projetado)" in html

            # Zero referências legadas no HTML renderizado
            for forbidden in [
                "resultados.",
                "detalhesValuation",
                "importedPrecoJusto",
                "importedPrecoTeto",
                "parametrosModificados",
            ]:
                assert forbidden not in html, f"Binding legado proibido encontrado no HTML: {forbidden}"

            # Static asset servido
            static_resp = client.get("/static/calculator.js")
            assert static_resp.status_code == 200


class TestJsBackendRoundTripContract:
    def test_all_models_build_request_and_hydrate_roundtrip(self, auth_client: TestClient):
        # 1. Gera payloads em JS para todos os modos/modelos e valida no endpoint SSOT
        js_reqs = _run_node_harness("""
const out = {};

// DCF FCLF
const c1 = makeComponent();
c1.tickersList = [{ ticker: 'sapr4', precoAtual: 5.5 }];
c1.fclf = 600;
c1.anosProjecao = 3;
c1.taxasCrescimento = [6.0, 5.0, 4.0];
c1.wacc = 12.0;
c1.crescPerp = 3.0;
c1.dividaLiquida = 2000;
c1.passivosContingentes = 1000;
c1.pctContingenciaDedutivel = 100;
c1.outrosPassivos = 500;
c1.numAcoes = 1000;
c1.prazoConcessaoAnos = 25;
c1.rabIndenizavelMi = 1500;
c1.dpaProjetado = 0.45;
c1.pctJcp = 50;
out.dcf_fclf = c1.buildCalculationRequest();

// DCF Componentes CPC 03
const c2 = makeComponent();
c2.tickersList = [{ ticker: 'WEGE3', precoAtual: 45 }];
c2.dcfInputMode = 'componentes';
c2.fco = 3000;
c2.jurosPagos = 200;
c2.jurosPagosNoFco = true;
c2.capexProjetado = 800;
c2.taxasCrescimento = [10, 8, 6];
c2.wacc = 12.5;
c2.crescPerp = 4.0;
c2.dividaLiquida = -500;
c2.numAcoes = 4000;
out.dcf_comp = c2.buildCalculationRequest();

// DCF Curva J
const c3 = makeComponent();
c3.tickersList = [{ ticker: 'RAIL3', precoAtual: 20 }];
c3.dcfInputMode = 'j_curve';
c3.anosProjecao = 3;
c3.fluxosExplicitos = [-200, 100, 500];
c3.wacc = 12.0;
c3.crescPerp = 3.5;
c3.dividaLiquida = 1500;
c3.numAcoes = 1800;
out.dcf_jcurve = c3.buildCalculationRequest();

// Gordon Single & Multistage
const c4 = makeComponent();
c4.modeloAtual = 'gordon_ddm';
c4.tickersList = [{ ticker: 'BBAS3', precoAtual: 28 }];
c4.tipoInstituicao = 'banco';
c4.vpa = 30;
c4.roe = 20;
c4.wacc = 14;
c4.crescPerp = 4;
c4.payoutBanco = 40;
c4.numAcoes = 2800;
c4.useMultistageDdm = false;
out.gordon_single = c4.buildCalculationRequest();

c4.useMultistageDdm = true;
c4.taxasCrescimento = [8, 6, 5];
out.gordon_multi = c4.buildCalculationRequest();

// SOTP Holding
const c5 = makeComponent();
c5.modeloAtual = 'sotp_holding';
c5.tickersList = [{ ticker: 'ITSA4', precoAtual: 10 }];
c5.wacc = 12.5;
c5.dividaLiquida = 3000;
c5.numAcoes = 10300;
c5.descontoHolding = 20;
c5.despesasAdmHolding = 120;
c5.participacoes = [{
  nome: 'Itaú Unibanco',
  ticker: 'ITUB4',
  quantidade_acoes: 3500,
  preco_mercado: 34,
  preco_justo_intrinseco: 40,
  valuation_ref: { valuation_json_path: '/nonexistent/path.json' },
  dpa_esperado: 2.4,
}];
out.sotp = c5.buildCalculationRequest();

// Saúde ANS
const c6 = makeComponent();
c6.modeloAtual = 'saude_ans';
c6.tickersList = [{ ticker: 'ODPV3', precoAtual: 12 }];
c6.receitaLiquida = 2000;
c6.sinistralidadeMlr = 70;
c6.despesasOpSaude = 12;
c6.ganhosFloat = 40;
c6.despesasJurosFixa = 10;
c6.retencaoAns = 10;
c6.payoutSaude = 60;
c6.wacc = 13;
c6.crescPerp = 3.5;
c6.taxasCrescimento = [10, 8, 6];
c6.numAcoes = 500;
c6.dividaLiquida = 2500;
out.saude = c6.buildCalculationRequest();

console.log(JSON.stringify(out));
""")

        assert js_reqs["gordon_single"]["taxas_crescimento_dpa"] is None
        assert js_reqs["sotp"]["participacoes"][0]["valuation_ref"] is None

        results = {}
        for key, req_payload in js_reqs.items():
            resp = auth_client.post("/api/calculate", json=req_payload)
            assert resp.status_code == 200, f"{key} falhou: {resp.text}"
            results[key] = resp.json()

        # 2. Hidrata cada ValuationResult no JS e reconstrói request -> recalcula com preços idênticos
        rebuilt = _run_node_harness(f"""
const results = {json.dumps(results)};
const out = {{}};
for (const [key, res] of Object.entries(results)) {{
  const comp = makeComponent();
  comp.hydrateFromValuationResult(res, 25.0);
  out[key] = {{
    modelo: comp.modeloAtual,
    dcfInputMode: comp.dcfInputMode,
    useMultistageDdm: comp.useMultistageDdm,
    rebuiltRequest: comp.buildCalculationRequest(),
    resultadosListLen: comp.resultadosList.length,
    precoJustoFromResult: comp.resultado.preco_justo,
  }};
}}
console.log(JSON.stringify(out));
""")

        for key, orig in results.items():
            info = rebuilt[key]
            assert info["modelo"] == orig["modelo"]
            assert info["resultadosListLen"] == 1
            assert info["precoJustoFromResult"] == orig["preco_justo"]

            resp2 = auth_client.post("/api/calculate", json=info["rebuiltRequest"])
            assert resp2.status_code == 200, f"Roundtrip {key} falhou: {resp2.text}"
            roundtrip_res = resp2.json()
            assert roundtrip_res["preco_justo"] == orig["preco_justo"]
            assert roundtrip_res["preco_teto"] == orig["preco_teto"]

    def test_decomposicao_g1_clears_when_g1_changes_and_jcurve_resizes(self, auth_client: TestClient):
        base_payload = {
            "modelo": "dcf_fcff",
            "ticker": "WEGE3",
            "fclf_inicial": 1000.0,
            "taxas_crescimento": [6.0, 5.0, 4.0],
            "wacc": 12.0,
            "cresc_perp": 3.5,
            "num_acoes": 1000.0,
            "growth_context": {
                "historico_fcf": [800.0, 900.0, 1000.0],
                "cagr_historico": 11.8,
                "market_share_dinamica": "ganho",
                "decomposicao_g1": [3.5, 1.5, 1.0],
                "analise_competitiva": "Líder setorial",
            },
            "audit": {
                "ano_base": 2025,
                "trimestre_itr": 4,
                "fonte_evidencia": "DFP 2025",
                "empresa": "WEG S.A.",
                "setor": "Indústria",
                "justificativa": "Teste",
            },
        }
        resp = auth_client.post("/api/calculate", json=base_payload)
        assert resp.status_code == 200, resp.text
        hydrated_result = resp.json()

        out = _run_node_harness(f"""
const res = {json.dumps(hydrated_result)};
const comp = makeComponent();
comp.hydrateFromValuationResult(res);
const reqSameG1 = comp.buildCalculationRequest();

comp.taxasCrescimento[0] = 8.5;
const reqEditedG1 = comp.buildCalculationRequest();

// Testa resize em modo J-curve via $watch('anosProjecao')
const jc = makeComponent();
jc.init();
jc.setDcfInputMode('j_curve');
jc.anosProjecao = 7;
jc.__triggerWatch('anosProjecao', 7);

// Testa importarJSON rejeitando v1 e aceitando canônico
const imp = makeComponent();
imp.jsonParaImportar = JSON.stringify({{ ticker: 'VALE3', fclf: 100, precoJusto: 50 }});
imp.importarJSON();
const alertCountAfterV1 = imp.__alerts.length;

imp.jsonParaImportar = JSON.stringify(res);
imp.importarJSON();

if (jc._calcTimer) clearTimeout(jc._calcTimer);
console.log(JSON.stringify({{
  reqSameG1,
  reqEditedG1,
  jcLenTaxas: jc.taxasCrescimento.length,
  jcLenFluxos: jc.fluxosExplicitos.length,
  alertCountAfterV1,
  importedOk: imp.resultado !== null && imp.resultado.ticker === 'WEGE3',
}}));
""")

        assert out["reqSameG1"]["growth_context"]["decomposicao_g1"] == [3.5, 1.5, 1.0]
        assert out["reqSameG1"]["audit"]["empresa"] == "WEG S.A."
        assert out["reqEditedG1"]["growth_context"]["decomposicao_g1"] is None
        assert out["jcLenTaxas"] == 7
        assert out["jcLenFluxos"] == 7
        assert out["alertCountAfterV1"] == 1
        assert out["importedOk"] is True

        # Request com G1 editado não deve dar 422 por soma de decomposicao_g1
        resp_edited = auth_client.post("/api/calculate", json=out["reqEditedG1"])
        assert resp_edited.status_code == 200, resp_edited.text

    def test_recalculate_save_load_history_and_autoroute_methods(self, auth_client: TestClient):
        calc_resp = auth_client.post(
            "/api/calculate",
            json={
                "modelo": "gordon_ddm",
                "ticker": "ITUB4",
                "vpa": 25.0,
                "roe": 20.0,
                "ke": 14.0,
                "cresc_perp": 4.0,
                "payout": 45.0,
                "num_acoes": 9800.0,
            },
        )
        assert calc_resp.status_code == 200
        gordon_result = calc_resp.json()

        out = _run_node_harness(f"""
const gordonResult = {json.dumps(gordon_result)};
const savedPayloads = [];
const comp = makeComponent();

// Simula 422 do /api/calculate
context.fetch = async (url, opts) => {{
  if (url === '/api/calculate') {{
    return {{ ok: false, status: 422, json: async () => ({{ detail: 'WACC inválido' }}) }};
  }}
  if (url === '/valuations') {{
    savedPayloads.push(JSON.parse(opts.body));
    return {{ ok: true, json: async () => ({{ id: 1 }}) }};
  }}
  if (url === '/api/route/ITUB4') {{
    return {{ ok: true, json: async () => ({{ ticker: 'ITUB4', modelo_recomendado: 'gordon_ddm' }}) }};
  }}
  return {{ ok: true, json: async () => ({{}}) }};
}};

await comp.recalculate();
const erroAfter422 = comp.erroCalculo;
const resultAfter422 = comp.resultado;

// Simula 200 OK do /api/calculate e salvarValuation()
context.fetch = async (url, opts) => {{
  if (url === '/api/calculate') {{
    return {{ ok: true, status: 200, json: async () => gordonResult }};
  }}
  if (url === '/valuations') {{
    savedPayloads.push(JSON.parse(opts.body));
    return {{ ok: true, json: async () => ({{ id: 1 }}) }};
  }}
  if (url === '/api/route/ITUB4') {{
    return {{ ok: true, json: async () => ({{ ticker: 'ITUB4', modelo_recomendado: 'gordon_ddm' }}) }};
  }}
  return {{ ok: true, json: async () => ({{}}) }};
}};

await comp.autoRouteTicker(0);
await comp.recalculate();
await comp.salvarValuation();

// Testa carregarValuationFormulario(item) vindo de ValuationRecordResponse
const compHist = makeComponent();
compHist.ocultarResultados = true;
compHist.carregarValuationFormulario({{
  id: 10,
  ticker: 'ITUB4',
  modelo: 'gordon_ddm',
  preco_atual: 33.5,
  preco_justo: gordonResult.preco_justo,
  preco_teto: gordonResult.preco_teto,
  margem_seguranca: gordonResult.margem_seguranca,
  result: gordonResult,
  criado_em: '2026-12-06T20:00:00Z',
}});

console.log(JSON.stringify({{
  erroAfter422,
  resultAfter422,
  savedPayloads,
  histModelo: compHist.modeloAtual,
  histTicker: compHist.tickersList[0].ticker,
  histPreco: compHist.tickersList[0].precoAtual,
  histOcultar: compHist.ocultarResultados,
  histAba: compHist.abaAtual,
  histPrecoJusto: compHist.resultado.preco_justo,
}}));
""")

        assert out["erroAfter422"] == "WACC inválido"
        assert out["resultAfter422"] is None
        assert len(out["savedPayloads"]) == 1
        assert out["savedPayloads"][0]["result"] == gordon_result
        assert out["histModelo"] == "gordon_ddm"
        assert out["histTicker"] == "ITUB4"
        assert out["histPreco"] == 33.5
        assert out["histOcultar"] is False
        assert out["histAba"] == "calculadora"
        assert out["histPrecoJusto"] == gordon_result["preco_justo"]

    def test_saude_ans_null_taxas_with_capped_cresc_perp_roundtrip_parity(
        self, auth_client: TestClient
    ):
        resp = auth_client.post(
            "/api/calculate",
            json={
                "modelo": "saude_ans",
                "ticker": "ODPV3",
                "receita_liquida": 2000.0,
                "sinistralidade_mlr_pct": 70.0,
                "ganhos_float": 30.0,
                "despesas_juros_fixa": 5.0,
                "ke": 13.0,
                "cresc_perp": 6.0,
                "taxas_crescimento_receita": None,
                "num_acoes": 500.0,
            },
        )
        assert resp.status_code == 200, resp.text
        orig = resp.json()
        assert orig["cresc_perp_efetivo"] == 4.5

        out = _run_node_harness(f"""
const orig = {json.dumps(orig)};
const comp = makeComponent();
comp.hydrateFromValuationResult(orig, 12.0);
console.log(JSON.stringify({{
  taxasCrescimento: comp.taxasCrescimento,
  rebuiltRequest: comp.buildCalculationRequest(),
}}));
""")
        resp2 = auth_client.post("/api/calculate", json=out["rebuiltRequest"])
        assert resp2.status_code == 200, resp2.text
        rt = resp2.json()
        assert rt["preco_justo"] == orig["preco_justo"]
        assert rt["preco_teto"] == orig["preco_teto"]
