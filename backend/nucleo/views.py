from datetime import date

from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.response import Response
from rest_framework.views import APIView

from . import pessoas as pes
from . import prioridade as motor
from . import revisao_semanal as rs
from . import services
from .models import Area, Bloco, ItemCaptura, Pessoa, Projeto, Rotina, SugestaoIA, Tarefa, TarefaPessoa
from .serializers import (
    AdiarTarefaSerializer,
    AreaSerializer,
    BlocoSerializer,
    CancelarTarefaSerializer,
    ClarificarSerializer,
    ConcluirBlocoSerializer,
    EnviarMensagemSerializer,
    EventoCalendarioSerializer,
    EventoTarefaSerializer,
    IniciarBlocoSerializer,
    ItemCapturaSerializer,
    ListaRapidaSerializer,
    MeuDiaQuebrouSerializer,
    MoverNaSemanaSerializer,
    PerfilSerializer,
    PessoaSerializer,
    ProjetoSerializer,
    RevisaoSerializer,
    RotinaSerializer,
    SairBlocoSerializer,
    TarefaSerializer,
)


def _erro(exc: Exception) -> Response:
    return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


def _dia(request) -> date:
    texto = request.query_params.get("dia")
    return date.fromisoformat(texto) if texto else services.hoje()


class ExecutaServicoMixin:
    """Roda uma ação de serviço sobre o objeto da URL e devolve o serializado, ou 400 com a mensagem do ValueError."""

    def _executa(self, fn, *args, **kw):
        try:
            objeto = fn(self.get_object(), *args, **kw)
        except ValueError as exc:
            return _erro(exc)
        return Response(self.get_serializer(objeto).data)


class DoUsuarioViewSet(viewsets.ModelViewSet):
    """CRUD restrito aos objetos do usuário autenticado."""

    def get_queryset(self):
        return self.queryset.filter(usuario=self.request.user)

    def perform_create(self, serializer):
        serializer.save(usuario=self.request.user)


class AreaViewSet(DoUsuarioViewSet):
    queryset = Area.objects.all()
    serializer_class = AreaSerializer

    def perform_create(self, serializer):
        extra = {"usuario": self.request.user}
        if "ordem" not in self.request.data:
            extra["ordem"] = services.proxima_ordem_de_area(self.request.user)  # a área nova vai para o fim
        serializer.save(**extra)

    def destroy(self, request, *args, **kwargs):
        try:
            services.excluir_area(self.get_object())
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProjetoViewSet(DoUsuarioViewSet):
    """Projetos pelos serviços (#142): as mesmas regras de área e campos que a tela usa."""

    queryset = Projeto.objects.select_related("area")
    serializer_class = ProjetoSerializer

    def perform_create(self, serializer):
        serializer.instance = services.criar_projeto(self.request.user, serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = services.atualizar_projeto(serializer.instance, serializer.validated_data)


class RotinaViewSet(DoUsuarioViewSet):
    """Rotinas pelos serviços: a RRULE é validada e excluir cancela a ocorrência aberta (#75)."""

    queryset = Rotina.objects.select_related("area")
    serializer_class = RotinaSerializer

    def perform_create(self, serializer):
        serializer.instance = services.criar_rotina(self.request.user, serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = services.atualizar_rotina(serializer.instance, serializer.validated_data)

    def perform_destroy(self, instance):
        services.excluir_rotina(instance)


class PessoaViewSet(DoUsuarioViewSet):
    queryset = Pessoa.objects.all()
    serializer_class = PessoaSerializer

    def get_queryset(self):
        return services.filtrar_por_nome(super().get_queryset(), self.request.query_params.get("busca", ""))

    def perform_create(self, serializer):
        serializer.instance = services.criar_pessoa(self.request.user, serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = services.atualizar_pessoa(serializer.instance, serializer.validated_data)

    def perform_destroy(self, instance):
        services.excluir_pessoa(instance)

    @action(detail=True, methods=["get"])
    def resumo(self, request, pk=None):
        d = services.detalhe_pessoa(self.get_object())
        return Response(
            {
                "pessoa": PessoaSerializer(d["pessoa"]).data,
                "espera_de_voce": [
                    {
                        "tarefa": e["tarefa"].pk,
                        "titulo": e["tarefa"].titulo,
                        "prazo": e["prazo"],
                        "folga": e["folga"],
                        "em_risco": e["em_risco"],
                    }
                    for e in d["espera_de_voce"]
                ],
                "voce_espera": [_aguardando(i) for i in d["voce_espera"]],
                "minha_pontualidade": _pontualidade_json(d["minha_pontualidade"]),
                "pontualidade_dela": _pontualidade_json(d["pontualidade_dela"]),
                "ultimo_contato": d["ultimo_contato"],
                "proxima_cobranca": d["proxima_cobranca"],
            }
        )


def _pontualidade_json(p) -> dict:
    return {"total": p.total, "no_prazo": p.no_prazo, "pct": p.pct, "atraso_medio": p.atraso_medio}


def _aguardando(item) -> dict:
    return {
        "vinculo": item["vinculo"].pk,
        "tarefa": item["tarefa"].pk,
        "titulo": item["tarefa"].titulo,
        "pessoa": item["pessoa"].pk,
        "pessoa_nome": item["pessoa"].nome,
        "dias": item["dias"],
        "ultima_cobranca": item["ultima_cobranca"],
        "proxima_cobranca": item["proxima_cobranca"],
        "cobrar_hoje": item["cobrar_hoje"],
    }


def _mensagem(sugestao: SugestaoIA) -> dict:
    c = sugestao.conteudo
    p = get_object_or_404(Pessoa, pk=c["pessoa"], usuario=sugestao.usuario)
    canais = []
    for canal in pes.CANAIS:
        url = pes.link_mensagem(
            canal, c["texto"], assunto=sugestao.tarefa.titulo, whatsapp=p.whatsapp, email=p.email, teams=p.teams
        )
        if url:
            canais.append({"canal": canal, "url": url})
    return {
        "id": sugestao.pk,
        "vinculo": c["vinculo"],
        "pessoa": c["pessoa"],
        "motivo": c["motivo"],
        "texto": c["texto"],
        "origem": c["origem"],
        "canais": canais,
        "status": sugestao.status,
    }


@api_view(["POST"])
def redigir_mensagem(request, pk):
    vinculo = get_object_or_404(
        TarefaPessoa.objects.select_related("tarefa", "pessoa"), pk=pk, tarefa__usuario=request.user
    )
    try:
        sugestao = services.redigir_mensagem(vinculo, novo=bool(request.data.get("novo")))
    except ValueError as exc:
        return _erro(exc)
    return Response(_mensagem(sugestao), status=status.HTTP_201_CREATED)


@api_view(["POST"])
def enviar_mensagem(request, pk):
    sugestao = get_object_or_404(SugestaoIA, pk=pk, usuario=request.user, tipo=services.TIPO_MENSAGEM)
    ser = EnviarMensagemSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    try:
        link = services.enviar_mensagem(sugestao, **ser.validated_data)
    except ValueError as exc:
        return _erro(exc)
    return Response({"link": link})


@api_view(["GET"])
def expectativas_em_risco(request):
    return Response(
        [
            {
                "vinculo": e["vinculo"].pk,
                "tarefa": e["tarefa"].pk,
                "titulo": e["tarefa"].titulo,
                "pessoa": e["pessoa"].pk,
                "pessoa_nome": e["pessoa"].nome,
                "prazo": e["prazo"],
                "folga": e["folga"],
            }
            for e in services.expectativas_em_risco(request.user)
        ]
    )


@api_view(["GET"])
def aguardando(request):
    return Response([_aguardando(i) for i in services.aguardando(request.user)])


@api_view(["POST"])
def cobrei(request, pk):
    vinculo = get_object_or_404(
        TarefaPessoa.objects.select_related("tarefa", "pessoa"), pk=pk, tarefa__usuario=request.user
    )
    try:
        services.registrar_cobranca(vinculo)
    except ValueError as exc:
        return _erro(exc)
    return Response(_aguardando(services.item_aguardando(vinculo)))


class CapturaViewSet(
    mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    """Caixa de entrada: capturar sem decidir nada; clarificar, mandar para a lista rápida ou descartar depois."""

    serializer_class = ItemCapturaSerializer

    def get_queryset(self):
        qs = ItemCaptura.objects.filter(usuario=self.request.user)
        status_ = self.request.query_params.get("status", ItemCaptura.Status.PENDENTE)
        return qs if status_ == "todos" else qs.filter(status=status_)

    def perform_create(self, serializer):
        d = serializer.validated_data
        serializer.instance = services.capturar(
            self.request.user, d["texto"], d.get("origem", "texto"), d.get("transcricao", "")
        )

    def _item(self, pk):
        return get_object_or_404(ItemCaptura, pk=pk, usuario=self.request.user)

    @action(detail=True, methods=["post"])
    def clarificar(self, request, pk=None):
        item = self._item(pk)
        ser = ClarificarSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        dados = dict(ser.validated_data)
        pessoas = [(v["pessoa"], v["relacao"]) for v in dados.pop("pessoas", [])]
        try:
            tarefa = services.clarificar(item, dados, pessoas)
        except ValueError as exc:
            return _erro(exc)
        return Response(TarefaSerializer(tarefa, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="lista-rapida")
    def lista_rapida(self, request, pk=None):
        item = self._item(pk)
        ser = ListaRapidaSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        try:
            tarefa = services.para_lista_rapida(item, ser.validated_data["area"], ser.validated_data["minutos"])
        except ValueError as exc:
            return _erro(exc)
        return Response(TarefaSerializer(tarefa, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def descartar(self, request, pk=None):
        try:
            services.descartar(self._item(pk))
        except ValueError as exc:
            return _erro(exc)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TarefaViewSet(ExecutaServicoMixin, DoUsuarioViewSet):
    queryset = Tarefa.objects.select_related("area").prefetch_related("vinculos__pessoa")
    serializer_class = TarefaSerializer
    filterset_fields = ["status", "area", "projeto", "esforco"]

    def perform_create(self, serializer):
        tarefa = serializer.save(usuario=self.request.user)
        services.recalcular_prioridade(tarefa)
        services.evento(tarefa, "criada", origem="api")

    @transaction.atomic
    def perform_update(self, serializer):
        """Mudar o status pelo PATCH passa pelos serviços, que gravam `concluida_em` e o evento da tarefa."""
        anterior = serializer.instance.status
        novo = serializer.validated_data.pop("status", anterior)
        tarefa = serializer.save()
        if anterior == Tarefa.Status.ABERTA and novo == Tarefa.Status.CONCLUIDA:
            services.recalcular_prioridade(tarefa)
            services.concluir_tarefa(tarefa)
        elif anterior == Tarefa.Status.CONCLUIDA and novo == Tarefa.Status.ABERTA:
            services.reabrir_tarefa(tarefa)
        elif anterior == Tarefa.Status.ABERTA and novo == Tarefa.Status.CANCELADA:
            services.cancelar_tarefa(tarefa)
        else:
            if novo != anterior:
                tarefa.status = novo
                tarefa.save(update_fields=["status"])
            services.recalcular_prioridade(tarefa)

    @action(detail=True, methods=["post"])
    def concluir(self, request, pk=None):
        return self._executa(services.concluir_tarefa)

    @action(detail=True, methods=["post"])
    def reabrir(self, request, pk=None):
        return self._executa(services.reabrir_tarefa)

    @action(detail=True, methods=["post"])
    def adiar(self, request, pk=None):
        ser = AdiarTarefaSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return self._executa(services.adiar_tarefa, **ser.validated_data)

    @action(detail=True, methods=["post"])
    def cancelar(self, request, pk=None):
        ser = CancelarTarefaSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return self._executa(services.cancelar_tarefa, **ser.validated_data)

    @action(detail=True, methods=["get"])
    def historico(self, request, pk=None):
        """Eventos da tarefa, mais antigos primeiro (M18)."""
        return Response(EventoTarefaSerializer(services.historico_da_tarefa(self.get_object()), many=True).data)

    @action(detail=True, methods=["get"])
    def prioridade(self, request, pk=None):
        """A nota, as respostas e o cálculo, para a tela 'Por que esta prioridade' (M05)."""
        tarefa = self.get_object()
        av = services.avaliar_tarefa(tarefa)
        return Response(
            {
                "prioridade": av.prioridade,
                "faixa": av.faixa,
                "rotulo": av.rotulo,
                "importancia": av.importancia,
                "urgencia": av.urgencia,
                "folga": av.folga,
                "destino": av.destino,
                "explicacao": av.explicacao,
                "perguntas": [
                    {"chave": k, "texto": t, "resposta": (tarefa.respostas_importancia or {}).get(k, 0)}
                    for k, t in motor.PERGUNTAS_IMPORTANCIA.items()
                ],
            }
        )


class HojeView(APIView):
    """Plano do dia: capacidade, blocos de foco e tarefas leves (M01)."""

    def get(self, request):
        p = services.plano_do_dia(request.user, _dia(request))
        ctx = {"request": request}
        return Response(
            {
                "dia": p["dia"],
                "capacidade": p["capacidade"],
                "planejados": p["planejados"],
                "ocupacao": p["ocupacao"],
                "folga_diaria": p["folga_diaria"],
                "blocos": BlocoSerializer(p["blocos"], many=True, context=ctx).data,
                "tarefas_leves": TarefaSerializer(p["tarefas_leves"], many=True, context=ctx).data,
                "eventos": EventoCalendarioSerializer(p["eventos"], many=True).data,
                "rotinas": TarefaSerializer(p["rotinas"], many=True, context=ctx).data,
            }
        )


@api_view(["POST"])
def gerar_plano(request):
    plano = services.gerar_plano_do_dia(request.user, _dia(request))
    return Response(
        {"capacidade": plano.capacidade, "blocos": len(plano.slots), "nao_couberam": plano.nao_couberam},
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
def meu_dia_quebrou(request):
    ser = MeuDiaQuebrouSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    return Response(services.meu_dia_quebrou(request.user, dia=_dia(request), **ser.validated_data))


@api_view(["POST"])
def simular_meu_dia_quebrou(request):
    ser = MeuDiaQuebrouSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    blocos_uteis = ser.validated_data["blocos_uteis"]
    return Response(services.simular_meu_dia_quebrou(request.user, blocos_uteis=blocos_uteis, dia=_dia(request)))


def _proposta(sugestao) -> dict | None:
    if sugestao is None:
        return None
    c = sugestao.conteudo
    return {
        "id": sugestao.pk,
        "inicio": c["inicio"],
        "capacidade": c["capacidade"],
        "dias": c["atual"]["dias"],
        "nao_couberam": c["atual"]["nao_couberam"],
        "ajustada": c["atual"] != c["original"],
    }


def _proposta_ou_404(request):
    sugestao = services.proposta_da_semana(request.user)
    if sugestao is None:
        raise Http404("sem proposta pendente para esta semana")
    return sugestao


class SemanaView(APIView):
    """Blocos de cada dia da semana e a proposta pendente (M28, D04)."""

    def get(self, request):
        s = services.semana_planejada(request.user)
        ctx = {"request": request}
        dias = [
            {
                "dia": d["dia"],
                "capacidade": d["capacidade"],
                "planejados": d["planejados"],
                "blocos": BlocoSerializer(d["blocos"], many=True, context=ctx).data,
                "rotinas": [
                    {
                        "rotina": r["rotina"].pk,
                        "nome": r["rotina"].nome,
                        "horario": r["horario"].isoformat() if r["horario"] else None,
                        "duracao_min": r["rotina"].duracao_min,
                        "concluida": r["concluida"],
                    }
                    for r in d["rotinas"]
                ],
            }
            for d in s["dias"]
        ]
        return Response({"dias": dias, "proposta": _proposta(s["proposta"])})


@api_view(["POST"])
def propor_semana(request):
    return Response(_proposta(services.propor_semana(request.user)), status=status.HTTP_201_CREATED)


@api_view(["POST"])
def mover_na_semana(request):
    ser = MoverNaSemanaSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    try:
        sugestao = services.mover_na_proposta(_proposta_ou_404(request), **ser.validated_data)
    except ValueError as exc:
        return _erro(exc)
    return Response(_proposta(sugestao))


@api_view(["POST"])
def aprovar_semana(request):
    return Response(services.aprovar_semana(_proposta_ou_404(request)))


class BlocoViewSet(ExecutaServicoMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = BlocoSerializer

    def get_queryset(self):
        return Bloco.objects.filter(usuario=self.request.user).select_related("tarefa", "tarefa__area")

    @action(detail=False, methods=["get"], url_path="em-foco")
    def em_foco(self, request):
        """O bloco em foco agora (M07, M08), ou 204 sem corpo."""
        bloco = services.bloco_em_foco(request.user)
        if bloco is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(BlocoSerializer(bloco, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def iniciar(self, request, pk=None):
        ser = IniciarBlocoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        return self._executa(services.iniciar_bloco, minutos=d.get("minutos"), checklist=d.get("checklist"))

    @action(detail=True, methods=["post"])
    def concluir(self, request, pk=None):
        ser = ConcluirBlocoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        return self._executa(
            services.concluir_bloco,
            d["resultado"],
            blocos_restantes=d.get("blocos_restantes"),
            nova_proxima_acao=d.get("nova_proxima_acao", ""),
        )

    @action(detail=True, methods=["post"])
    def sair(self, request, pk=None):
        ser = SairBlocoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return self._executa(services.sair_do_bloco, ser.validated_data["motivo"])


class RevisaoDiariaView(APIView):
    """Planejado vs. real do dia (M25); POST salva atenção e intenção de amanhã."""

    def get(self, request):
        r = services.resumo_revisao_diaria(request.user, _dia(request))
        r["revisao"] = RevisaoSerializer(r["revisao"]).data if r["revisao"] else None
        return Response(r)

    def post(self, request):
        ser = RevisaoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        rev = services.salvar_revisao_diaria(
            request.user,
            dia=_dia(request),
            atencao=d.get("atencao", ""),
            intencao_amanha=d.get("intencao_amanha", ""),
            notas=d.get("notas", ""),
        )
        return Response(RevisaoSerializer(rev).data, status=status.HTTP_201_CREATED)


class PerfilView(APIView):
    def get(self, request):
        return Response(PerfilSerializer(services.perfil_de(request.user)).data)

    def patch(self, request):
        ser = PerfilSerializer(services.perfil_de(request.user), data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(ser.data)


@api_view(["GET"])
def exportar(request):
    resposta = Response(services.exportar_dados(request.user))
    resposta["Content-Disposition"] = f'attachment; filename="prumo-dados-{services.hoje():%Y-%m-%d}.json"'
    return resposta


@api_view(["DELETE"])
def excluir_conta(request):
    try:
        services.excluir_conta(request.user, str(request.data.get("senha") or ""))
    except ValueError as erro:
        return Response({"senha": [str(erro)]}, status=status.HTTP_400_BAD_REQUEST)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
def importar(request):
    try:
        resumo = services.importar_dados(request.user, request.data)
    except ValueError as erro:
        return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
    return Response({"importados": resumo}, status=status.HTTP_201_CREATED)


# --------------------------------------------------------------------------- revisão semanal guiada (P18)
def _passo_revisao(passo) -> dict:
    return {
        "indice": passo["indice"],
        "total": passo["total"],
        "chave": passo["chave"],
        "titulo": passo["titulo"],
        "vazio": passo["vazio"],
        "perguntas": [
            {
                "chave": p.chave,
                "texto": p.texto,
                "opcoes": [{"valor": valor, "rotulo": rotulo} for valor, rotulo in p.opcoes],
                "aceita_texto": p.aceita_texto,
            }
            for p in passo["perguntas"]
        ],
        "respondidas": passo["respondidas"],
        "concluida": passo["concluida"],
    }


def _revisao_semanal(revisao, passo: int | None = None) -> dict:
    atual = services.passo_da_revisao(revisao, passo)
    return {
        "id": revisao.pk,
        "data": revisao.data,
        "passo": revisao.metricas.get("passo", 1),
        "concluida": atual["concluida"],
        "passos": [{"indice": n, "chave": p.chave, "titulo": p.titulo} for n, p in enumerate(rs.PASSOS, start=1)],
        "atual": _passo_revisao(atual),
    }


@api_view(["GET"])
def revisao_semanal(request):
    revisao = services.revisao_semanal(request.user)
    passo = request.query_params.get("passo")
    try:
        if passo is not None:
            services.ir_para_passo(revisao, int(passo) if passo.isdigit() else 0)
        return Response(_revisao_semanal(revisao))
    except ValueError as exc:
        return _erro(exc)


@api_view(["POST"])
def responder_revisao(request):
    revisao = services.revisao_semanal(request.user)
    try:
        resposta = services.responder_revisao(
            revisao,
            str(request.data.get("chave", "")),
            str(request.data.get("opcao", "")),
            str(request.data.get("texto", "")),
        )
    except ValueError as exc:
        return _erro(exc)
    return Response(resposta)


@api_view(["POST"])
def concluir_revisao_semanal(request):
    revisao = services.concluir_revisao_semanal(services.revisao_semanal(request.user))
    return Response(_revisao_semanal(revisao))


# --------------------------------------------------------------------------- notificações (P19)
@api_view(["GET"])
def notificacoes(request):
    itens = services.notificacoes_de(request.user)
    return Response(
        {
            "nao_lidas": services.nao_lidas(request.user),
            "results": [
                {
                    "id": n.pk,
                    "tipo": n.tipo,
                    "titulo": n.titulo,
                    "texto": n.texto,
                    "url": n.url,
                    "criada_em": n.criada_em,
                    "lida_em": n.lida_em,
                }
                for n in itens
            ],
        }
    )


@api_view(["POST"])
def marcar_notificacoes_lidas(request):
    return Response({"marcadas": services.marcar_lidas(request.user)})
