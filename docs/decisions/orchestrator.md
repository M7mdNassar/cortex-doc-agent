# Orchestrator as a Bounded State Machine

## Status
Accepted.

## Context
The system must coordinate three agents — Retriever, Analyst, and Answer — with feedback loops, budgets, retries, and explicit insufficiency handling. We explored using an LLM to dynamically route the workflow, but this traded determinism for unbounded API costs and unpredictable loops.

## Decision
The Orchestrator is implemented as a **Bounded Python State Machine** using an Enum and a deterministic `while` loop. 

The state machine:
- Explicitly defines its states (`received`, `retrieved`, `analyzed`, `answer_ready`).
- Enforces a hard loop limit (`max_loops = 2`) to satisfy the PDF's Feedback Loop requirement without runaway execution.
- Operates as the central data bus, passing the `EvidencePackage` from the Retriever to the Analyst, and finally passing the Analyst's tool outputs to the Answer agent.

## Consequences
- **Easier:** Highly testable, reproducible, and zero LLM overhead for orchestration.
- **Harder:** Adding a new agent requires a code change, not a prompt edit. This is intentional—the problem is a bounded pipeline.