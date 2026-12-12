function parseNum(val, def = 0) {
  if (val === undefined || val === null || val === "") return def;
  const num = Number(val);
  return Number.isNaN(num) ? def : num;
}

function parseOptionalNum(val) {
  if (val === undefined || val === null || val === "") return null;
  const num = Number(val);
  return Number.isNaN(num) ? null : num;
}

document.addEventListener("alpine:init", () => {
  Alpine.data("valuationApp", () => ({
    // Estado das Abas e Histórico
    abaAtual: "calculadora",
    salvando: false,
    historico: [],
    filtroApenasRecentes: true,

    // Estado SSOT de Cálculo (Backend Python)
    resultado: null,
    calculando: false,
    erroCalculo: null,
    _calcAbortController: null,
    _calcTimer: null,
    _hydrating: false,
    auditMetadata: null,

    // Variáveis Comuns da Calculadora
    modeloAtual: "dcf_fcff",
    tickersList: [{ ticker: "VALE3", precoAtual: 62.5 }],
    ntnb: 6.0,
    ipca: 3.5,
    anosProjecao: 5,
    taxasCrescimento: [5.0, 5.0, 4.0, 4.0, 3.0],
    wacc: 12.0,
    crescPerp: 2.5,
    dividaLiquida: 35000,
    numAcoes: 4500,
    margemSeguranca: 20,
    pctJcp: 0.0,
    aliquotaIrrfJcp: 15.0,
    ocultarResultados: false,
    precosTempoReal: {},
    modalImportarAberto: false,
    jsonParaImportar: "",

    // 1. DCF por FCFF
    dcfInputMode: "fclf", // "fclf" | "componentes" | "j_curve"
    fclf: 25000,
    fco: null,
    jurosPagos: null,
    jurosPagosNoFco: true,
    fluxosExplicitos: null,
    passivosContingentes: 0.0,
    pctContingenciaDedutivel: null,
    passivosRegulatorios: 0.0,
    outrosPassivos: 0.0,
    aliquotaIrCsll: 34.0,
    prazoConcessaoAnos: null,
    rabIndenizavelMi: 0.0,
    alavancagemOtimaPct: null,
    dpaProjetado: 0.0,
    ifrs16Expurgado: false,
    capexMinimoHistorico: null,
    capexProjetado: null,
    normalizarCapexFluxo: true,
    tetoCrescimentoOligopolio: null,
    growthContext: null,
    _importedG1: null,

    // 2. Gordon & DDM (Bancos e Seguradoras)
    tipoInstituicao: "banco",
    vpa: 20.0,
    roe: 18.0,
    payoutBanco: 50.0,
    dpaProjetadoBanco: null,
    useMultistageDdm: false,
    alinharDpaBaseAno1: true,
    roe10a: null,
    pddAtual: null,
    pddMedia5a: null,
    sinistralidadeAtual: null,
    sinistralidadeMedia5a: null,
    prazoAcordoAnos: null,
    modoPenalizacao: "gradual",

    // 3. SOTP Holding
    descontoHolding: 20.0,
    despesasAdmHolding: 0.0,
    aliquotaIrHoldingPct: 0.0,
    deduzirDespesasDoDesconto: true,
    dpaProjetadoHolding: null,
    participacoes: [],

    // 4. Saúde Suplementar ANS
    receitaLiquida: 0.0,
    sinistralidadeMlr: 80.0,
    despesasOpSaude: 12.0,
    retencaoAns: 10.0,
    ganhosFloat: 0.0,
    despesasJurosFixa: 0.0,
    payoutSaude: 60.0,
    aliquotaIrSaude: 34.0,
    reinvestirRetencaoVoluntariaNoFloat: true,

    resetarParametrosModelos() {
      this.auditMetadata = null;
      this.erroCalculo = null;
      this.ipca = 3.5;
      this.aliquotaIrrfJcp = 15.0;

      // DCF
      this.dcfInputMode = "fclf";
      this.fco = null;
      this.jurosPagos = null;
      this.jurosPagosNoFco = true;
      this.fluxosExplicitos = null;
      this.passivosContingentes = 0.0;
      this.pctContingenciaDedutivel = null;
      this.passivosRegulatorios = 0.0;
      this.outrosPassivos = 0.0;
      this.aliquotaIrCsll = 34.0;
      this.prazoConcessaoAnos = null;
      this.rabIndenizavelMi = 0.0;
      this.alavancagemOtimaPct = null;
      this.dpaProjetado = 0.0;
      this.ifrs16Expurgado = false;
      this.capexMinimoHistorico = null;
      this.capexProjetado = null;
      this.normalizarCapexFluxo = true;
      this.tetoCrescimentoOligopolio = null;
      this.growthContext = null;
      this._importedG1 = null;

      // Gordon & DDM
      this.tipoInstituicao = "banco";
      this.vpa = 20.0;
      this.roe = 18.0;
      this.payoutBanco = 50.0;
      this.dpaProjetadoBanco = null;
      this.useMultistageDdm = false;
      this.alinharDpaBaseAno1 = true;
      this.roe10a = null;
      this.pddAtual = null;
      this.pddMedia5a = null;
      this.sinistralidadeAtual = null;
      this.sinistralidadeMedia5a = null;
      this.prazoAcordoAnos = null;
      this.modoPenalizacao = "gradual";

      // SOTP Holding
      this.descontoHolding = 20.0;
      this.despesasAdmHolding = 0.0;
      this.aliquotaIrHoldingPct = 0.0;
      this.deduzirDespesasDoDesconto = true;
      this.dpaProjetadoHolding = null;
      this.participacoes = [];

      // Saúde ANS
      this.receitaLiquida = 0.0;
      this.sinistralidadeMlr = 80.0;
      this.despesasOpSaude = 12.0;
      this.retencaoAns = 10.0;
      this.ganhosFloat = 0.0;
      this.despesasJurosFixa = 0.0;
      this.payoutSaude = 60.0;
      this.aliquotaIrSaude = 34.0;
      this.reinvestirRetencaoVoluntariaNoFloat = true;
    },

    mudarModelo(novo) {
      if (novo === this.modeloAtual) return;
      this.modeloAtual = novo;
      this.resultado = null;
      this.erroCalculo = null;
      this.auditMetadata = null;

      if (novo === "gordon_ddm") {
        this.dividaLiquida = 0;
        if (!this.vpa || this.vpa <= 0) this.vpa = 20.0;
        if (!this.roe || this.roe <= 0) this.roe = 18.0;
        if (this.wacc <= this.crescPerp) this.wacc = 14.0;
      } else if (novo === "sotp_holding") {
        if (this.descontoHolding === undefined || this.descontoHolding === "") {
          this.descontoHolding = 20.0;
        }
      } else if (novo === "saude_ans") {
        if (!this.sinistralidadeMlr) this.sinistralidadeMlr = 80.0;
        if (!this.retencaoAns) this.retencaoAns = 10.0;
        if (this.wacc <= this.crescPerp) this.wacc = 13.0;
      }

      this.recalculate();
    },

    setDcfInputMode(mode) {
      if (mode === this.dcfInputMode) return;
      this.dcfInputMode = mode;
      if (mode === "j_curve") {
        const n = Math.max(1, Math.min(20, parseInt(this.anosProjecao, 10) || 5));
        if (!Array.isArray(this.fluxosExplicitos) || this.fluxosExplicitos.length === 0) {
          const seed = parseNum(this.fclf, 100);
          this.fluxosExplicitos = Array.from({ length: n }, () => seed);
        } else {
          this._resizeFluxosExplicitos(n);
        }
      }
      this.scheduleRecalculate();
    },

    _resizeTaxasCrescimento(num) {
      const newArray = [...this.taxasCrescimento];
      if (num > newArray.length) {
        const lastRate = newArray.length > 0 ? newArray[newArray.length - 1] : 0;
        for (let i = newArray.length; i < num; i++) newArray.push(lastRate);
      } else if (num < newArray.length) {
        newArray.length = num;
      }
      this.taxasCrescimento = newArray;
    },

    _resizeFluxosExplicitos(num) {
      const current = Array.isArray(this.fluxosExplicitos)
        ? [...this.fluxosExplicitos]
        : [];
      if (num > current.length) {
        const lastFlow =
          current.length > 0 ? current[current.length - 1] : parseNum(this.fclf, 100);
        for (let i = current.length; i < num; i++) current.push(lastFlow);
      } else if (num < current.length) {
        current.length = num;
      }
      this.fluxosExplicitos = current;
    },

    adicionarParticipacao() {
      this.participacoes.push({
        nome: "Nova Investida",
        ticker: "",
        quantidade_acoes: 100.0,
        preco_mercado: 10.0,
        preco_justo_intrinseco: 12.0,
        valuation_ref: null,
        dpa_esperado: 0.5,
      });
      this.scheduleRecalculate();
    },

    removerParticipacao(index) {
      if (this.participacoes.length > 0) {
        this.participacoes.splice(index, 1);
        this.scheduleRecalculate();
      }
    },

    adicionarTicker() {
      this.tickersList.push({ ticker: "", precoAtual: 0 });
    },

    removerTicker(index) {
      if (this.tickersList.length > 1) {
        this.tickersList.splice(index, 1);
      }
    },

    init() {
      this.$watch("anosProjecao", (val) => {
        if (this._hydrating) return;
        let num = parseInt(val, 10) || 1;
        if (num > 20) num = 20;
        if (num < 1) num = 1;

        this._resizeTaxasCrescimento(num);
        if (this.modeloAtual === "dcf_fcff" && this.dcfInputMode === "j_curve") {
          this._resizeFluxosExplicitos(num);
        }
        this.scheduleRecalculate();
      });

      this.recalculate();
    },

    buildCalculationRequest() {
      const primaryTicker =
        (this.tickersList[0]?.ticker || "ATIVO3").trim().toUpperCase() || "ATIVO3";
      const ntnbVal = parseOptionalNum(this.ntnb);
      const ipcaVal = parseNum(this.ipca, 3.5);
      const waccVal = parseNum(this.wacc, 12.0);
      const crescPerpVal = parseNum(this.crescPerp, 2.5);
      const numAcoesVal = parseNum(this.numAcoes, 1.0);
      const margemVal = parseNum(this.margemSeguranca, 20.0);
      const pctJcpVal = parseNum(this.pctJcp, 0.0);
      const aliquotaIrrfJcpVal = parseNum(this.aliquotaIrrfJcp, 15.0);
      const audit = this.auditMetadata
        ? JSON.parse(JSON.stringify(this.auditMetadata))
        : null;

      if (this.modeloAtual === "gordon_ddm") {
        return {
          modelo: "gordon_ddm",
          ticker: primaryTicker,
          tipo: this.tipoInstituicao || "banco",
          ntnb: ntnbVal,
          ipca: ipcaVal,
          vpa: parseNum(this.vpa, 0.0),
          roe: parseNum(this.roe, 0.0),
          ke: waccVal,
          cresc_perp: crescPerpVal,
          payout: parseOptionalNum(this.payoutBanco),
          dpa_projetado: parseOptionalNum(this.dpaProjetadoBanco),
          taxas_crescimento_dpa: this.useMultistageDdm
            ? this.taxasCrescimento.map((t) => parseNum(t, 0.0))
            : null,
          alinhar_dpa_base_ano1: Boolean(this.alinharDpaBaseAno1),
          num_acoes: numAcoesVal,
          margem_seguranca: margemVal,
          pct_jcp: pctJcpVal,
          aliquota_irrf_jcp: aliquotaIrrfJcpVal,
          modo_penalizacao: this.modoPenalizacao || "gradual",
          roe_10a: parseOptionalNum(this.roe10a),
          pdd_atual: parseOptionalNum(this.pddAtual),
          pdd_media_5a: parseOptionalNum(this.pddMedia5a),
          sinistralidade_atual: parseOptionalNum(this.sinistralidadeAtual),
          sinistralidade_media_5a: parseOptionalNum(this.sinistralidadeMedia5a),
          prazo_acordo_anos: parseOptionalNum(this.prazoAcordoAnos),
          audit,
        };
      }

      if (this.modeloAtual === "sotp_holding") {
        return {
          modelo: "sotp_holding",
          ticker: primaryTicker,
          ntnb: ntnbVal !== null ? ntnbVal : 6.0,
          ipca: ipcaVal,
          participacoes: (this.participacoes || []).map((p) => {
            const pIntr = parseOptionalNum(p.preco_justo_intrinseco);
            return {
              nome: p.nome || "",
              ticker: (p.ticker || "").trim().toUpperCase(),
              quantidade_acoes: parseNum(p.quantidade_acoes, 0.0),
              preco_mercado: parseNum(p.preco_mercado, 0.0),
              preco_justo_intrinseco: pIntr,
              valuation_ref:
                pIntr !== null && pIntr > 0 ? null : p.valuation_ref || null,
              dpa_esperado: parseNum(p.dpa_esperado, 0.0),
            };
          }),
          divida_liquida_holding: parseNum(this.dividaLiquida, 0.0),
          num_acoes_holding: numAcoesVal,
          desconto_holding_pct: parseNum(this.descontoHolding, 20.0),
          despesas_adm_holding: parseNum(this.despesasAdmHolding, 0.0),
          ke_holding: waccVal,
          aliquota_ir_holding_pct: parseNum(this.aliquotaIrHoldingPct, 0.0),
          deduzir_despesas_do_desconto: Boolean(this.deduzirDespesasDoDesconto),
          margem_seguranca: margemVal,
          dpa_projetado_holding: parseOptionalNum(this.dpaProjetadoHolding),
          pct_jcp: pctJcpVal,
          aliquota_irrf_jcp: aliquotaIrrfJcpVal,
          audit,
        };
      }

      if (this.modeloAtual === "saude_ans") {
        return {
          modelo: "saude_ans",
          ticker: primaryTicker,
          ntnb: ntnbVal !== null ? ntnbVal : 6.0,
          ipca: ipcaVal,
          receita_liquida: parseNum(this.receitaLiquida, 0.0),
          sinistralidade_mlr_pct: parseNum(this.sinistralidadeMlr, 80.0),
          despesas_adm_comerciais_pct: parseNum(this.despesasOpSaude, 12.0),
          ganhos_float: parseNum(this.ganhosFloat, 0.0),
          despesas_juros_fixa: parseNum(this.despesasJurosFixa, 0.0),
          aliquota_ir_csll_pct: parseNum(this.aliquotaIrSaude, 34.0),
          exigencia_capital_ans_pct: parseNum(this.retencaoAns, 10.0),
          payout_sustentavel_pct: parseNum(this.payoutSaude, 60.0),
          ke: waccVal,
          cresc_perp: crescPerpVal,
          taxas_crescimento_receita:
            Array.isArray(this.taxasCrescimento) && this.taxasCrescimento.length > 0
              ? this.taxasCrescimento.map((t) => parseNum(t, 0.0))
              : null,
          reinvestir_retencao_voluntaria_no_float: Boolean(
            this.reinvestirRetencaoVoluntariaNoFloat,
          ),
          num_acoes: numAcoesVal,
          divida_liquida: parseNum(this.dividaLiquida, 0.0),
          margem_seguranca: margemVal,
          pct_jcp: pctJcpVal,
          aliquota_irrf_jcp: aliquotaIrrfJcpVal,
          audit,
        };
      }

      // Default: dcf_fcff
      const aliquota = parseNum(this.aliquotaIrCsll, 34.0);
      const prazoConc = parseOptionalNum(this.prazoConcessaoAnos);
      const concessao =
        prazoConc !== null
          ? {
              prazo_concessao_anos: parseInt(prazoConc, 10),
              rab_indenizavel_mi: parseNum(this.rabIndenizavelMi, 0.0),
            }
          : null;

      const capexMin = parseOptionalNum(this.capexMinimoHistorico);
      const capexProj = parseOptionalNum(this.capexProjetado);
      const tetoOligo = parseOptionalNum(this.tetoCrescimentoOligopolio);
      const hasTelecom =
        Boolean(this.ifrs16Expurgado) ||
        capexMin !== null ||
        capexProj !== null ||
        !this.normalizarCapexFluxo ||
        tetoOligo !== null;
      const telecom = hasTelecom
        ? {
            ifrs16_expurgado: Boolean(this.ifrs16Expurgado),
            capex_minimo_historico: capexMin,
            capex_projetado: capexProj,
            normalizar_capex_fluxo: Boolean(this.normalizarCapexFluxo),
            teto_crescimento_oligopolio: tetoOligo,
          }
        : null;

      let growthCtx = null;
      if (this.growthContext) {
        growthCtx = JSON.parse(JSON.stringify(this.growthContext));
        const currentG1 =
          Array.isArray(this.taxasCrescimento) && this.taxasCrescimento.length > 0
            ? parseNum(this.taxasCrescimento[0], null)
            : null;
        if (
          this._importedG1 !== null &&
          currentG1 !== null &&
          Math.abs(currentG1 - this._importedG1) > 1e-6
        ) {
          growthCtx.decomposicao_g1 = null;
        }
      }

      let fclfInicial = null;
      let fcffComponentes = null;
      let taxasCresc = [];
      let fluxosExp = null;

      if (this.dcfInputMode === "componentes") {
        fcffComponentes = {
          fco: parseNum(this.fco, 0.0),
          juros_pagos: parseOptionalNum(this.jurosPagos),
          capex_projetado: parseNum(this.capexProjetado, 0.0),
          juros_pagos_no_fco: Boolean(this.jurosPagosNoFco),
          aliquota_ir_csll: aliquota,
        };
        taxasCresc = this.taxasCrescimento.map((t) => parseNum(t, 0.0));
      } else if (this.dcfInputMode === "j_curve") {
        fluxosExp = (this.fluxosExplicitos || []).map((f) => parseNum(f, 0.0));
      } else {
        fclfInicial = parseNum(this.fclf, 0.0);
        taxasCresc = this.taxasCrescimento.map((t) => parseNum(t, 0.0));
      }

      return {
        modelo: "dcf_fcff",
        ticker: primaryTicker,
        ntnb: ntnbVal !== null ? ntnbVal : 6.0,
        fclf_inicial: fclfInicial,
        fcff_componentes: fcffComponentes,
        taxas_crescimento: taxasCresc,
        fluxos_explicitos: fluxosExp,
        wacc: waccVal,
        alavancagem_otima_pct: parseOptionalNum(this.alavancagemOtimaPct),
        cresc_perp: crescPerpVal,
        divida: {
          divida_financeira_liquida: parseNum(this.dividaLiquida, 0.0),
          passivos_contingentes: parseNum(this.passivosContingentes, 0.0),
          pct_contingencia_dedutivel: parseOptionalNum(
            this.pctContingenciaDedutivel,
          ),
          passivos_regulatorios: parseNum(this.passivosRegulatorios, 0.0),
          outros_passivos: parseNum(this.outrosPassivos, 0.0),
          aliquota_ir_csll: aliquota,
        },
        concessao,
        num_acoes: numAcoesVal,
        margem_seguranca: margemVal,
        dpa_projetado: parseNum(this.dpaProjetado, 0.0),
        pct_jcp: pctJcpVal,
        aliquota_irrf_jcp: aliquotaIrrfJcpVal,
        growth_context: growthCtx,
        telecom,
        audit,
      };
    },

    scheduleRecalculate() {
      if (this._calcTimer) clearTimeout(this._calcTimer);
      this._calcTimer = setTimeout(() => {
        this._calcTimer = null;
        this.recalculate();
      }, 250);
    },

    async recalculate() {
      if (this._calcTimer) {
        clearTimeout(this._calcTimer);
        this._calcTimer = null;
      }
      if (this._calcAbortController) {
        this._calcAbortController.abort();
      }

      const controller = new AbortController();
      this._calcAbortController = controller;
      this.calculando = true;
      this.erroCalculo = null;

      try {
        const payload = this.buildCalculationRequest();
        const res = await fetch("/api/calculate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          signal: controller.signal,
        });

        if (!res.ok) {
          let detail = `Erro ao calcular (${res.status})`;
          try {
            const errData = await res.json();
            if (typeof errData?.detail === "string") {
              detail = errData.detail;
            } else if (Array.isArray(errData?.detail)) {
              detail = errData.detail
                .map((d) => d.msg || JSON.stringify(d))
                .join("; ");
            }
          } catch (_) {}
          this.erroCalculo = detail;
          this.resultado = null;
          return;
        }

        const data = await res.json();
        this.resultado = data;
        this.erroCalculo = null;
      } catch (err) {
        if (err && err.name === "AbortError") return;
        this.erroCalculo =
          err?.message || "Erro de comunicação com o servidor.";
      } finally {
        if (this._calcAbortController === controller) {
          this.calculando = false;
          this._calcAbortController = null;
        }
      }
    },

    hydrateFromValuationResult(result, currentPriceOverride = null) {
      if (!result || !result.modelo || !result.inputs || !result.detalhes) {
        throw new Error(
          "ValuationResult inválido: esperado modelo, inputs e detalhes.",
        );
      }

      if (this._calcTimer) {
        clearTimeout(this._calcTimer);
        this._calcTimer = null;
      }
      if (this._calcAbortController) {
        this._calcAbortController.abort();
        this._calcAbortController = null;
      }

      this._hydrating = true;
      queueMicrotask(() => {
        this._hydrating = false;
      });

      this.resetarParametrosModelos();

      const inp = result.inputs;
      this.modeloAtual = result.modelo;
      this.auditMetadata = inp.audit || result.audit || null;

      const ticker = (result.ticker || inp.ticker || "").trim().toUpperCase();
      const existingPrice = this.tickersList[0]
        ? parseNum(this.tickersList[0].precoAtual, 0)
        : 0;
      const preco =
        currentPriceOverride !== null && currentPriceOverride !== undefined
          ? parseNum(currentPriceOverride, 0)
          : existingPrice;
      this.tickersList = [{ ticker: ticker || "ATIVO3", precoAtual: preco }];

      this.ntnb = inp.ntnb !== undefined ? inp.ntnb : 6.0;
      this.ipca = parseNum(inp.ipca, 3.5);
      this.margemSeguranca = parseNum(inp.margem_seguranca, 20.0);
      this.crescPerp =
        inp.cresc_perp !== undefined ? parseNum(inp.cresc_perp, 2.5) : 2.5;
      this.pctJcp = parseNum(inp.pct_jcp, 0.0);
      this.aliquotaIrrfJcp = parseNum(inp.aliquota_irrf_jcp, 15.0);

      if (result.modelo === "dcf_fcff") {
        this.wacc = parseNum(inp.wacc, 12.0);
        this.numAcoes = parseNum(inp.num_acoes, 1.0);
        this.alavancagemOtimaPct = inp.alavancagem_otima_pct ?? null;
        this.dpaProjetado = parseNum(inp.dpa_projetado, 0.0);

        const div = inp.divida || {};
        this.dividaLiquida = parseNum(div.divida_financeira_liquida, 0.0);
        this.passivosContingentes = parseNum(div.passivos_contingentes, 0.0);
        this.pctContingenciaDedutivel = div.pct_contingencia_dedutivel ?? null;
        this.passivosRegulatorios = parseNum(div.passivos_regulatorios, 0.0);
        this.outrosPassivos = parseNum(div.outros_passivos, 0.0);
        this.aliquotaIrCsll = parseNum(div.aliquota_ir_csll, 34.0);

        this.prazoConcessaoAnos = inp.concessao?.prazo_concessao_anos ?? null;
        this.rabIndenizavelMi = parseNum(
          inp.concessao?.rab_indenizavel_mi,
          0.0,
        );

        this.ifrs16Expurgado = Boolean(inp.telecom?.ifrs16_expurgado);
        this.capexMinimoHistorico = inp.telecom?.capex_minimo_historico ?? null;
        this.capexProjetado =
          inp.telecom?.capex_projetado ??
          inp.fcff_componentes?.capex_projetado ??
          null;
        this.normalizarCapexFluxo = inp.telecom?.normalizar_capex_fluxo ?? true;
        this.tetoCrescimentoOligopolio =
          inp.telecom?.teto_crescimento_oligopolio ?? null;

        this.growthContext = inp.growth_context
          ? JSON.parse(JSON.stringify(inp.growth_context))
          : null;

        if (
          Array.isArray(inp.fluxos_explicitos) &&
          inp.fluxos_explicitos.length > 0
        ) {
          this.dcfInputMode = "j_curve";
          this.fluxosExplicitos = inp.fluxos_explicitos.map(Number);
          this.anosProjecao = this.fluxosExplicitos.length;
          this.taxasCrescimento =
            Array.isArray(result.projecoes) &&
            result.projecoes.length === this.fluxosExplicitos.length
              ? result.projecoes.map((p) => parseNum(p.crescimento_pct, 0.0))
              : this.fluxosExplicitos.map(() => 0.0);
          this.fclf =
            inp.fclf_inicial !== null && inp.fclf_inicial !== undefined
              ? parseNum(inp.fclf_inicial, 0.0)
              : parseNum(
                  result.detalhes?.fclf_inicial_efetivo,
                  this.fluxosExplicitos[0],
                );
          this._importedG1 = null;
        } else if (
          inp.fcff_componentes &&
          (inp.fclf_inicial === null || inp.fclf_inicial === undefined)
        ) {
          this.dcfInputMode = "componentes";
          this.fco = parseNum(inp.fcff_componentes.fco, 0.0);
          this.jurosPagos = inp.fcff_componentes.juros_pagos ?? null;
          this.jurosPagosNoFco = inp.fcff_componentes.juros_pagos_no_fco ?? true;
          this.capexProjetado =
            inp.fcff_componentes.capex_projetado ?? this.capexProjetado;
          if (
            inp.fcff_componentes.aliquota_ir_csll !== undefined &&
            inp.divida?.aliquota_ir_csll === undefined
          ) {
            this.aliquotaIrCsll = parseNum(
              inp.fcff_componentes.aliquota_ir_csll,
              34.0,
            );
          }
          this.fclf = parseNum(result.detalhes?.fclf_inicial_efetivo, 0.0);
          this.taxasCrescimento = Array.isArray(inp.taxas_crescimento)
            ? inp.taxas_crescimento.map(Number)
            : [];
          this.anosProjecao = this.taxasCrescimento.length || 5;
          this._importedG1 =
            this.taxasCrescimento.length > 0 ? this.taxasCrescimento[0] : null;
        } else {
          this.dcfInputMode = "fclf";
          this.fclf = parseNum(
            inp.fclf_inicial,
            parseNum(result.detalhes?.fclf_inicial_efetivo, 0.0),
          );
          this.taxasCrescimento = Array.isArray(inp.taxas_crescimento)
            ? inp.taxas_crescimento.map(Number)
            : [];
          this.anosProjecao = this.taxasCrescimento.length || 5;
          this._importedG1 =
            this.taxasCrescimento.length > 0 ? this.taxasCrescimento[0] : null;
        }
      } else if (result.modelo === "gordon_ddm") {
        this.tipoInstituicao = inp.tipo || "banco";
        this.vpa = parseNum(inp.vpa, 20.0);
        this.roe = parseNum(inp.roe, 18.0);
        this.wacc = parseNum(inp.ke, 14.0);
        this.payoutBanco = inp.payout ?? null;
        this.dpaProjetadoBanco = inp.dpa_projetado ?? null;
        this.numAcoes = parseNum(inp.num_acoes, 1.0);
        this.dividaLiquida = 0;
        this.modoPenalizacao = inp.modo_penalizacao || "gradual";
        this.roe10a = inp.roe_10a ?? null;
        this.pddAtual = inp.pdd_atual ?? null;
        this.pddMedia5a = inp.pdd_media_5a ?? null;
        this.sinistralidadeAtual = inp.sinistralidade_atual ?? null;
        this.sinistralidadeMedia5a = inp.sinistralidade_media_5a ?? null;
        this.prazoAcordoAnos = inp.prazo_acordo_anos ?? null;
        this.alinharDpaBaseAno1 = inp.alinhar_dpa_base_ano1 ?? true;

        const hasMulti =
          Array.isArray(inp.taxas_crescimento_dpa) &&
          inp.taxas_crescimento_dpa.length > 0;
        this.useMultistageDdm = Boolean(hasMulti);
        if (hasMulti) {
          this.taxasCrescimento = inp.taxas_crescimento_dpa.map(Number);
          this.anosProjecao = this.taxasCrescimento.length;
        } else {
          this.taxasCrescimento = [5.0, 5.0, 4.0, 4.0, 3.0];
          this.anosProjecao = 5;
        }
      } else if (result.modelo === "sotp_holding") {
        this.wacc = parseNum(inp.ke_holding, 12.0);
        this.dividaLiquida = parseNum(inp.divida_liquida_holding, 0.0);
        this.numAcoes = parseNum(inp.num_acoes_holding, 1.0);
        this.descontoHolding = parseNum(inp.desconto_holding_pct, 20.0);
        this.despesasAdmHolding = parseNum(inp.despesas_adm_holding, 0.0);
        this.aliquotaIrHoldingPct = parseNum(inp.aliquota_ir_holding_pct, 0.0);
        this.deduzirDespesasDoDesconto =
          inp.deduzir_despesas_do_desconto ?? true;
        this.dpaProjetadoHolding = inp.dpa_projetado_holding ?? null;

        const detStakes = Array.isArray(result.detalhes?.participacoes)
          ? result.detalhes.participacoes
          : [];
        const inpStakes = Array.isArray(inp.participacoes)
          ? inp.participacoes
          : [];
        this.participacoes = inpStakes.map((s, idx) => {
          const resolved = detStakes[idx];
          const pIntr =
            resolved?.preco_justo_intrinseco ?? s.preco_justo_intrinseco ?? null;
          return {
            nome: s.nome || resolved?.nome || "",
            ticker: (s.ticker || resolved?.ticker || "").toUpperCase(),
            quantidade_acoes: parseNum(
              s.quantidade_acoes,
              resolved?.quantidade_acoes_mi ?? 0,
            ),
            preco_mercado: parseNum(
              s.preco_mercado,
              resolved?.preco_mercado ?? 0,
            ),
            preco_justo_intrinseco: pIntr,
            valuation_ref: null,
            dpa_esperado: parseNum(
              s.dpa_esperado,
              resolved?.dpa_recebido_pela_holding ?? 0,
            ),
          };
        });
      } else if (result.modelo === "saude_ans") {
        this.receitaLiquida = parseNum(inp.receita_liquida, 0.0);
        this.sinistralidadeMlr = parseNum(inp.sinistralidade_mlr_pct, 80.0);
        this.despesasOpSaude = parseNum(inp.despesas_adm_comerciais_pct, 12.0);
        this.ganhosFloat = parseNum(inp.ganhos_float, 0.0);
        this.despesasJurosFixa = parseNum(inp.despesas_juros_fixa, 0.0);
        this.aliquotaIrSaude = parseNum(inp.aliquota_ir_csll_pct, 34.0);
        this.retencaoAns = parseNum(inp.exigencia_capital_ans_pct, 10.0);
        this.payoutSaude = parseNum(inp.payout_sustentavel_pct, 60.0);
        this.wacc = parseNum(inp.ke, 13.0);
        this.reinvestirRetencaoVoluntariaNoFloat =
          inp.reinvestir_retencao_voluntaria_no_float ?? true;
        this.numAcoes = parseNum(inp.num_acoes, 1.0);
        this.dividaLiquida = parseNum(inp.divida_liquida, 0.0);

        if (
          Array.isArray(inp.taxas_crescimento_receita) &&
          inp.taxas_crescimento_receita.length > 0
        ) {
          this.taxasCrescimento = inp.taxas_crescimento_receita.map(Number);
          this.anosProjecao = this.taxasCrescimento.length;
        } else {
          this.taxasCrescimento =
            Array.isArray(result.projecoes) && result.projecoes.length > 0
              ? result.projecoes.map((p) => Number(p.crescimento_pct))
              : Array(5).fill(result.cresc_perp_efetivo ?? this.crescPerp);
          this.anosProjecao = this.taxasCrescimento.length;
        }
      }

      this.resultado = result;
      this.erroCalculo = null;
      this.calculando = false;
    },

    importarJSON() {
      try {
        const raw = this.jsonParaImportar.trim();
        if (!raw) {
          alert("Por favor, cole o JSON no campo antes de importar.");
          return;
        }
        const data = JSON.parse(raw);
        if (!data || !data.modelo || !data.inputs || !data.detalhes) {
          throw new Error(
            "Formato inválido: esperado JSON canônico de ValuationResult (modelo, inputs, detalhes).",
          );
        }

        this.hydrateFromValuationResult(data);
        this.modalImportarAberto = false;
        this.jsonParaImportar = "";
        if (this.tickersList[0]?.ticker) {
          this.buscarPrecoNaBrapi(0);
        }
      } catch (err) {
        alert("Erro ao ler JSON: " + err.message);
      }
    },

    mudarAba(aba) {
      this.abaAtual = aba;
      if (aba === "historico") {
        this.carregarHistorico();
      }
    },

    async salvarValuation() {
      if (!this.resultado || this.erroCalculo) {
        alert("Corrija os erros matemáticos antes de salvar.");
        return;
      }

      this.salvando = true;
      try {
        const saves = this.tickersList.map((t) => {
          const payload = {
            ticker: (t.ticker || "").trim().toUpperCase(),
            preco_atual: parseNum(t.precoAtual, 0),
            result: this.resultado,
          };
          return fetch("/valuations", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          }).then((res) => {
            if (!res.ok) throw new Error(`Erro ao salvar ${t.ticker}`);
          });
        });

        await Promise.all(saves);
        alert(`${this.tickersList.length} valuation(s) salvo(s) com sucesso!`);
      } catch (e) {
        alert(e.message);
      } finally {
        this.salvando = false;
      }
    },

    async carregarHistorico() {
      try {
        const res = await fetch("/valuations");
        if (!res.ok) throw new Error("Erro ao buscar histórico");
        this.historico = await res.json();
        await this.atualizarPrecosHistorico();
      } catch (e) {
        console.error(e);
      }
    },

    async atualizarPrecosHistorico() {
      if (!this.historico || this.historico.length === 0) return;

      const tickersUnicos = [
        ...new Set(this.historico.map((item) => item.ticker)),
      ];

      await Promise.all(
        tickersUnicos.map(async (ticker) => {
          try {
            const resposta = await fetch(`/api/quote/${ticker}`);
            if (resposta.ok) {
              const dados = await resposta.json();
              if (dados.results && dados.results[0]) {
                this.precosTempoReal[ticker] =
                  dados.results[0].regularMarketPrice;
              }
            }
          } catch (erro) {
            console.error(`Erro ao atualizar preço de ${ticker}:`, erro);
          }
        }),
      );
    },

    async excluirValuation(id) {
      if (
        !confirm(
          "Tem certeza que deseja excluir este valuation permanentemente?",
        )
      ) {
        return;
      }
      try {
        const res = await fetch(`/valuations/${id}`, { method: "DELETE" });
        if (!res.ok) throw new Error("Erro ao excluir o registro.");
        await this.carregarHistorico();
      } catch (e) {
        alert(e.message);
      }
    },

    carregarValuationFormulario(item) {
      if (!item || !item.result) return;
      this.hydrateFromValuationResult(item.result, item.preco_atual);
      if (item.ticker && this.tickersList[0]) {
        this.tickersList[0].ticker = item.ticker;
      }
      this.ocultarResultados = false;
      this.mudarAba("calculadora");
    },

    get historicoFiltrado() {
      if (!this.filtroApenasRecentes) return this.historico;

      const tickersVistos = new Set();
      return this.historico.filter((item) => {
        if (tickersVistos.has(item.ticker)) return false;
        tickersVistos.add(item.ticker);
        return true;
      });
    },

    calcularDiferencaTeto(atual, teto) {
      if (!teto || teto === 0) return { texto: "-", cor: "text-slate-500" };
      const diff = atual / teto - 1;
      const percentual = Math.abs(diff * 100).toFixed(2) + "%";
      if (diff < 0) {
        return {
          texto: `${percentual} Abaixo do Teto`,
          cor: "text-emerald-400 font-bold",
        };
      }
      return {
        texto: `${percentual} Acima do Teto`,
        cor: "text-red-400 font-bold",
      };
    },

    fazerLogout() {
      fetch("/logout", { method: "POST" }).then(() => {
        window.location.href = "/";
      });
    },

    buscarPrecoNaBrapi(index) {
      const t = this.tickersList[index];
      if (!t || !t.ticker) return;
      fetch(`/api/quote/${t.ticker}`)
        .then((res) => res.json())
        .then((data) => {
          if (
            data.results &&
            data.results.length > 0 &&
            data.results[0].regularMarketPrice
          ) {
            t.precoAtual = data.results[0].regularMarketPrice;
          }
        })
        .catch(() => alert("Erro ao buscar cotação. Verifique o ticker."));
    },

    async autoRouteTicker(index) {
      const t = this.tickersList[index];
      if (!t || !t.ticker || !t.ticker.trim()) return null;
      try {
        const res = await fetch(
          `/api/route/${encodeURIComponent(t.ticker.trim().toUpperCase())}`,
        );
        if (!res.ok) return null;
        const decision = await res.json();
        if (
          decision?.modelo_recomendado &&
          decision.modelo_recomendado !== this.modeloAtual
        ) {
          this.mudarModelo(decision.modelo_recomendado);
        }
        return decision;
      } catch (_) {
        return null;
      }
    },

    get resultadosList() {
      if (!this.resultado) return [];
      const precoJusto = parseNum(this.resultado.preco_justo, 0);
      const precoTeto = parseNum(this.resultado.preco_teto, 0);
      const hasErro = Boolean(this.erroCalculo);

      return this.tickersList.map((t) => {
        const precoA = parseNum(t.precoAtual, 0);
        const margemReal =
          precoTeto > 0 ? ((precoA - precoTeto) / precoTeto) * 100 : 0;

        let status;
        if (precoJusto === 0 || hasErro) {
          status = {
            texto: "INVIÁVEL",
            cor: "text-red-400",
            bg: "bg-red-900/20",
            border: "border-red-700/50",
          };
        } else if (precoA <= precoTeto) {
          status = {
            texto: "COMPRAR (Abaixo do Teto)",
            cor: "text-emerald-400",
            bg: "bg-emerald-900/20",
            border: "border-emerald-700/50",
          };
        } else if (precoA < precoJusto) {
          status = {
            texto: "COMPRAR (Sem Margem)",
            cor: "text-blue-400",
            bg: "bg-blue-900/20",
            border: "border-blue-700/50",
          };
        } else {
          status = {
            texto: "NÃO COMPRAR (Cara)",
            cor: "text-red-400",
            bg: "bg-red-900/20",
            border: "border-red-700/50",
          };
        }

        return {
          ticker: t.ticker,
          precoAtual: precoA,
          margemReal,
          status,
          precoJusto,
          precoTeto,
        };
      });
    },

    formatMoney(val) {
      return new Intl.NumberFormat("pt-BR", {
        style: "currency",
        currency: "BRL",
      }).format(val || 0);
    },

    formatNum(val, decimals = 0) {
      return new Intl.NumberFormat("pt-BR", {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      }).format(val || 0);
    },

    formatData(isoString) {
      const d = new Date(isoString);
      return (
        d.toLocaleDateString("pt-BR") +
        " " +
        d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })
      );
    },
  }));
});
