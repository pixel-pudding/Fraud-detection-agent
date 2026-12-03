"""Step-budgeted investigation planner.

Agents are ranked by expected citable claims per unit of evidence cost, lifted
by what the case's own records suggest is worth looking at, and spending stops
at a budget. The budget is what makes the cost of a case controllable rather
than incidental, which matters once a live model is in the loop.

Implemented directly rather than through a workflow framework: the ordering is
a few lines, and keeping it dependency-free means the pipeline runs anywhere
the verifier runs.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pvfic.agents.base import Agent, AgentContext, AgentRun, ClaimIds


@dataclass
class Planner:
    budget: float = 7.0
    log: list[dict] = field(default_factory=list)

    def order(self, agents: list[Agent], ctx: AgentContext) -> list[Agent]:
        hinted = set(ctx.notes.get("priority_agents", ()))

        def key(agent: Agent) -> float:
            lift = 2.0 if agent.name in hinted else 1.0
            return -(agent.expected_yield * lift / max(agent.cost, 0.1))

        return sorted(agents, key=key)

    def run(self, ctx: AgentContext, agents: list[Agent], backend,
            nid: ClaimIds) -> list[AgentRun]:
        spent, runs = 0.0, []
        for agent in self.order(agents, ctx):
            if spent + agent.cost > self.budget:
                self.log.append({"agent": agent.name, "skipped": "budget exhausted"})
                continue
            run = agent.run(ctx, backend, nid)
            spent += agent.cost
            self.log.append({"agent": agent.name, "cost": agent.cost,
                             "claims": len(run.claims), "spent": round(spent, 2),
                             "evidence_calls": run.evidence_calls})
            runs.append(run)
        return runs
