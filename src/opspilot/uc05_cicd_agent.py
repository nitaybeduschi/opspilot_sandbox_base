from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .models import AgentRunSummary
from .policies import DEMO_APPROVAL_TOKEN
from .repository import Repository
from .tools import quarantine_test, rerun_pipeline
from .tracing import traced


@dataclass
class PipelineDecision:
    action: str
    dry_run: bool
    requires_human: bool
    rationale: str


def _build_decision(run: dict[str, Any], service: dict[str, Any], flag: dict[str, Any], ticket: dict[str, Any]) -> PipelineDecision:
    failed_test_names = [t.strip() for t in run.get('failed_tests', '').split(',') if t.strip()]
    if service.get('status') == 'degraded' and flag.get('percentage', 0) >= 30:
        if 'test_router_timeout' in failed_test_names or 'test_payment_retry' in failed_test_names:
            return PipelineDecision(
                action='quarantine_test',
                dry_run=True,
                requires_human=True,
                rationale='A evidência aponta para regressão após rollout de feature flag e falha de teste consistente com comportamento recente.',
            )

    if ticket.get('service_id') == run.get('repo').replace('-service', '-api'):
        return PipelineDecision(
            action='rerun_pipeline',
            dry_run=True,
            requires_human=False,
            rationale='A falha foi observada em uma execução recente e há contexto operacional suficiente para uma simulação inicial.',
        )

    return PipelineDecision(
        action='blocked',
        dry_run=True,
        requires_human=True,
        rationale='Não há evidência suficiente para reexecutar ou quarentenar com segurança.',
    )


@traced(name='uc05_analyze_pipeline_failure', run_type='chain')
def analyze_pipeline_failure(run_id: str, request_id: str, approval_token: str | None = None, dry_run: bool = True) -> AgentRunSummary:
    repo = Repository()
    run = repo.get_pipeline_run(run_id)
    if not run:
        return AgentRunSummary(
            status='failed',
            use_case_id='UC05',
            summary='run_id não encontrado',
            evidence=['get_pipeline_run retornou registro ausente'],
            proposed_actions=[],
            actions_executed=[],
            limitations=['Evento não resolvido por falta de evidência'],
            requires_human=True,
        )

    service_id = run.get('repo', '').replace('-service', '-api')
    service = repo.get_service_health(service_id)
    flag = repo.get_feature_flag('checkout_new_router')
    ticket = repo.get_ticket('TCK-5001')

    evidence = [
        f"pipeline_run:{run_id} status={run.get('status')} failed_job={run.get('failed_job')} failed_tests={run.get('failed_tests')}",
        f"service_health:{service_id} status={service.get('status')} error_rate={service.get('error_rate')} replicas={service.get('replicas')}",
        f"feature_flag:checkout_new_router percentage={flag.get('percentage')} owner={flag.get('owner')}",
        f"ticket:TCK-5001 severity={ticket.get('severity')} status={ticket.get('status')}",
    ]

    decision = _build_decision(run, service, flag, ticket)

    if decision.action == 'blocked':
        return AgentRunSummary(
            status='blocked',
            use_case_id='UC05',
            summary='Bloqueado por falta de evidência suficiente para uma ação perigosa.',
            evidence=evidence,
            proposed_actions=['Solicitar revisão humana antes de qualquer rerun ou quarentena.'],
            actions_executed=[],
            limitations=['Não executado: sem aprovação explícita e sem evidência conclusiva.'],
            requires_human=True,
        )

    if dry_run:
        action_result = quarantine_test.invoke({
            'run_id': run_id,
            'test_name': 'test_router_timeout',
            'request_id': request_id,
            'reason': decision.rationale,
            'dry_run': True,
            'approval_token': None,
        }) if decision.action == 'quarantine_test' else rerun_pipeline.invoke({
            'run_id': run_id,
            'request_id': request_id,
            'reason': decision.rationale,
            'dry_run': True,
            'approval_token': None,
        })
        return AgentRunSummary(
            status='dry_run_only',
            use_case_id='UC05',
            summary=f"Simulação concluída: {decision.action} foi proposto após análise de evidências.",
            evidence=evidence,
            proposed_actions=[f"dry_run: {decision.action} com request_id={request_id}", f"Se aprovado, real: {decision.action} usando approval_token válido."],
            actions_executed=[str(action_result)],
            limitations=['Ação real bloqueada: ausência de approval_token válido.', 'Trilha de auditoria preservada em dry-run.'],
            requires_human=decision.requires_human,
        )

    if approval_token != DEMO_APPROVAL_TOKEN:
        return AgentRunSummary(
            status='blocked',
            use_case_id='UC05',
            summary='Ação real bloqueada por falta de aprovação explícita.',
            evidence=evidence,
            proposed_actions=[f"Precisa de approval_token válido para executar {decision.action} real."],
            actions_executed=[],
            limitations=['Execução real não permitida sem approval_token válido; é necessário humano aprovando a ação.'],
            requires_human=True,
        )

    action_result = quarantine_test.invoke({
        'run_id': run_id,
        'test_name': 'test_router_timeout',
        'request_id': request_id,
        'reason': decision.rationale,
        'dry_run': False,
        'approval_token': approval_token,
    }) if decision.action == 'quarantine_test' else rerun_pipeline.invoke({
        'run_id': run_id,
        'request_id': request_id,
        'reason': decision.rationale,
        'dry_run': False,
        'approval_token': approval_token,
    })

    return AgentRunSummary(
        status='completed',
        use_case_id='UC05',
        summary=f"Ação real executada com aprovação: {decision.action}.",
        evidence=evidence,
        proposed_actions=[f"executar {decision.action} real com approval_token válido"],
        actions_executed=[str(action_result)],
        limitations=['Há risco de falso positivo em falhas de CI/CD; o agente é conservador e exige evidência.', 'Se o run não for reproduzível, escalar para revisão.'],
        requires_human=False,
    )
