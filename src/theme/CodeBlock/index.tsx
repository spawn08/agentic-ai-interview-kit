import React, {type ReactNode} from 'react';
import CodeBlock from '@theme-original/CodeBlock';
import type {Props} from '@theme/CodeBlock';


export default function CodeBlockReader(props: Props): ReactNode {
  // Keep explicit fence titles authoritative. Only infer a file from a module header.
  const header = typeof props.children === 'string'
    ? props.children.match(/^(?:#\s*|""")([\w./-]+\.py)\b/)?.[1]
    : undefined;
  const title = props.title ?? (props.metastring?.includes('title=') ? undefined : header);
  return <CodeBlock {...props} title={title} />;
}
