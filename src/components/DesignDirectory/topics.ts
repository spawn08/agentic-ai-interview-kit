// One ordered directory for both the architecture sidebar and the study guide.
type Topic = [slug: string, title: string, question: string, project?: string];
type Group = {name: string; route?: string; topics: Topic[]};

export const groups: Group[] = [
  {name: 'Applications', route: 'architecture-design-questions', topics: [
    ['customer-support-agent', 'Customer support', 'Can a status lookup ever authorize a refund?', 'customer-support-agent'],
    ['research-agent', 'Research assistant', 'How do you verify two sources are independent?', 'research-agent'],
    ['code-assistant', 'Coding assistant', 'Which patch did CI actually test?', 'code-assistant-agent'],
    ['data-pipeline-agent', 'Data pipeline', 'When is it safe to publish a computed result?', 'data-pipeline-agent'],
    ['document-processing', 'Document processing', 'What happens to a low-confidence extraction?'],
    ['computer-use-agent', 'Computer use', 'What if the UI changes just before a click?'],
    ['devops-agent', 'DevOps assistant', 'Who authorizes a production change?'],
  ]},
  {name: 'Design fundamentals', route: 'principles--patterns', topics: [
    ['design-principles', 'Design principles', 'When is a workflow enough?'],
    ['tool-registry-design', 'Tool registry', 'How do you retire a tool while runs are active?'],
    ['data-layer-design', 'Data layer and retrieval', 'Which store owns the record when a RAG index is stale?', 'production-rag-engine'],
    ['memory-and-state-management', 'Run state', 'What should survive a worker restart?'],
    ['agent-memory-system', 'Long-term agent memory', 'How do you reconcile competing updates?'],
    ['hallucination-mitigation', 'Grounding answers', 'When should the agent abstain?'],
  ]},
  {name: 'Orchestration', topics: [
    ['persistent-agents', 'Persistent and always-on agents', 'What wakes a background run after the user leaves?', 'event-driven-agent'],
    ['workflow-orchestrator', 'Workflow orchestrator', 'How do you resume after a two-day approval?', 'multi-agent-orchestration'],
    ['agent-orchestration-at-scale', 'Scheduling at scale', 'How do you keep one tenant from crowding out others?'],
    ['agent-swarms', 'Agent swarms', 'When does an empty queue mean the work is done?'],
    ['multi-agent-communication', 'Multi-agent communication', 'When do you use a shared board instead of messages?'],
    ['agent-protocol-gateway', 'ACP and A2A', 'Which task identifiers survive a reconnect?'],
  ]},
  {name: 'Security and reliability', topics: [
    ['security-considerations', 'Enterprise safeguards', 'Can you account for data sent to a connector?'],
    ['enterprise-action-gateway', 'Action gateway', 'What if approval expires in the queue?'],
    ['error-handling-and-recovery', 'Failure recovery', 'When would a retry duplicate an action?'],
    ['observability-and-tracing', 'Tracing', 'Which spans explain a slow response?'],
    ['production-issues-and-debugging', 'Production debugging', 'How do you isolate the first failing component?'],
  ]},
  {name: 'Serving and evaluation', topics: [
    ['inference-serving', 'Inference serving', 'How do long prompts affect short chats?', 'llm-gateway'],
    ['agent-evaluation-platform', 'Evaluation platform', 'What if a fluent answer hides an incorrect outcome?', 'agent-evaluation-framework'],
    ['model-release-pipeline', 'Model release pipeline', 'How do you separate model gains from harness changes?'],
    ['observability-platform', 'Observability platform', 'Which signals are worth storing at scale?'],
  ]},
  {name: 'Industry cases', route: 'domain-specific-aec--manufacturing', topics: [
    ['healthcare-assistant', 'Healthcare assistant', 'Where must a clinician review the result?'],
    ['trading-agent', 'Trading systems', 'How do risk limits constrain a proposal?'],
    ['content-moderation', 'Content moderation', 'Which decisions need an appeals process?'],
    ['domain/rag-engineering-docs', 'Engineering document RAG', 'Which revision supports a claim?'],
    ['domain/cad-modifier-agent', 'CAD modification', 'How do you validate a geometry change?'],
    ['domain/design-review-system', 'Design review', 'How do reviewers resolve conflicting findings?'],
    ['domain/building-plan-generator', 'Building plans', 'Who verifies design constraints?'],
    ['domain/chatgpt-for-autodesk', 'Autodesk assistant', 'Which operations belong in the host application?'],
  ]},
];
