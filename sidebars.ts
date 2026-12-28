import type {SidebarsConfig} from '@docusaurus/plugin-content-docs';

import {groups} from './src/components/DesignDirectory/topics';

const sidebars: SidebarsConfig = {
  learningPath: [
    'index',
    {
      type: 'category',
      label: '1. Foundations',
      collapsed: false,
      link: {type: 'generated-index', description: 'Prerequisite knowledge for understanding agentic AI.'},
      items: [
        'foundations/llm-fundamentals',
        'foundations/reasoning-models',
        'foundations/prompting-techniques',
        'foundations/embeddings-and-vector-stores',
        'foundations/rag-basics',
        'foundations/fine-tuning-overview',
        'foundations/evaluation-metrics',
      ],
    },
    {
      type: 'category',
      label: '2. Core Concepts',
      collapsed: false,
      link: {type: 'generated-index', description: 'What makes an AI system agentic.'},
      items: [
        'core-concepts/what-are-agents',
        'core-concepts/tools-and-function-calling',
        'core-concepts/model-context-protocol',
        'core-concepts/planning-and-reasoning',
        'core-concepts/memory-systems',
        'core-concepts/context-engineering',
        'core-concepts/agent-architectures',
        'core-concepts/agent-interop-protocols',
        'core-concepts/guardrails-and-safety',
      ],
    },
    {
      type: 'category',
      label: '3. Design Patterns',
      link: {type: 'generated-index', description: 'Proven patterns for building agent behaviors.'},
      items: [
        'design-patterns/react-pattern',
        'design-patterns/chain-of-thought',
        'design-patterns/tool-use-pattern',
        'design-patterns/reflection-pattern',
        'design-patterns/multi-agent-pattern',
        'design-patterns/plan-and-execute',
        'design-patterns/self-refinement',
        'design-patterns/human-in-the-loop',
      ],
    },
    {
      type: 'category',
      label: '4. Frameworks',
      link: {type: 'generated-index', description: 'Hands-on guides for popular agentic AI frameworks.'},
      items: [
        'frameworks/langchain-overview',
        'frameworks/langgraph-deep-dive',
        'frameworks/crewai-guide',
        'frameworks/microsoft-agent-framework',
        'frameworks/llamaindex-agents',
        'frameworks/openai-responses-and-agents-sdk',
        'frameworks/framework-comparison',
        {
          type: 'category',
          label: 'Legacy',
          items: ['frameworks/autogen-guide', 'frameworks/semantic-kernel'],
        },
      ],
    },
    {
      type: 'category',
      label: '5. Code Walkthroughs',
      link: {type: 'generated-index', description: 'Pattern-focused code examples for building agentic AI systems.'},
      items: [
        'implementations/basic-react-agent',
        'implementations/rag-agent-with-tools',
        'implementations/multi-agent-crew',
        'implementations/langgraph-workflow',
        'implementations/tool-calling-agent',
        'implementations/evaluation-harness',
      ],
    },
  ],

  architectureDesign: [
    'architecture-design/design-map',
    'architecture-design/design-labs',
    ...groups.map(({name, route, topics}) => ({
      type: 'category' as const,
      label: name,
      collapsed: true,
      ...(route && {link: {type: 'generated-index' as const, slug: `/category/${route}`}}),
      items: topics.map(([slug, label]) => ({
        type: 'doc' as const, id: `architecture-design/${slug}`, label,
      })),
    })),
  ],

  cybersecurity: [
    'cybersecurity/overview',
    {
      type: 'category', label: '1. Secure an agent', collapsed: false,
      items: ['cybersecurity/threat-model', 'cybersecurity/agent-security',
        'cybersecurity/delegation', 'cybersecurity/incident-exercise'],
    },
    {
      type: 'category', label: '2. Security operations', collapsed: false,
      items: ['cybersecurity/soc-triage', 'projects/clean-architecture', 'cybersecurity/soc-evaluation'],
    },
    {
      type: 'category', label: '3. Enterprise controls', collapsed: false,
      items: ['cybersecurity/agent-identity-infrastructure', 'cybersecurity/secure-memory-architecture',
        'cybersecurity/data-governance', 'cybersecurity/enterprise-security-observability'],
    },
    {type: 'ref', id: 'architecture-design/security-considerations', label: 'Incident response'},
    {type: 'ref', id: 'core-concepts/guardrails-and-safety', label: 'Guardrails and safety'},
  ],

  projects: [
    'projects/build-map',
    {
      type: 'category',
      label: 'Real-World Projects',
      collapsed: false,
      link: {type: 'generated-index', description: 'Build guides with setup instructions, implementation files and checks.'},
      items: [
        'projects/customer-support-agent',
        'projects/research-agent',
        'projects/code-assistant-agent',
        'projects/data-pipeline-agent',
        'projects/llm-gateway',
        'projects/agent-evaluation-framework',
        'projects/multi-agent-orchestration',
        'projects/production-rag-engine',
        'projects/event-driven-agent',
      ],
    },
  ],

  interviewPrep: [
    {
      type: 'category',
      label: 'Interview Questions',
      collapsed: false,
      link: {type: 'generated-index', description: 'Comprehensive question bank for agentic AI interviews.'},
      items: [
        'interview-questions/foundational-qa',
        'interview-questions/agent-architecture-qa',
        'interview-questions/design-pattern-qa',
        'interview-questions/framework-qa',
        'interview-questions/coding-challenges',
        'interview-questions/behavioral-and-scenario',
      ],
    },
  ],
};

export default sidebars;
