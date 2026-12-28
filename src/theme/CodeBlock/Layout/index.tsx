import React, {useEffect, useRef, useState, type ReactNode} from 'react';
import clsx from 'clsx';
import {useCodeBlockContext} from '@docusaurus/theme-common/internal';
import Container from '@theme/CodeBlock/Container';
import Content from '@theme/CodeBlock/Content';
import WordWrapButton from '@theme/CodeBlock/Buttons/WordWrapButton';
import type {Props} from '@theme/CodeBlock/Layout';
import styles from '../styles.module.css';

function Copy({code}: {code: string}) {
  const [label, setLabel] = useState('Copy');
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  async function copy() {
    try {
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(code);
      } else {
        const {default: fallback} = await import('copy-text-to-clipboard');
        if (!fallback(code)) throw new Error('Clipboard unavailable');
      }
      setLabel('Copied');
    } catch {
      setLabel('Copy failed · select manually');
    }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setLabel('Copy'), 2500);
  }

  return <button type="button" onClick={copy} aria-live="polite">{label}</button>;
}

export default function Layout({className}: Props): ReactNode {
  const {metadata} = useCodeBlockContext();
  const {code, language, title} = metadata;
  const [expanded, setExpanded] = useState(false);
  const lines = code.trimEnd().split('\n').length;
  const long = lines > 32;
  return (
    <Container as="div" className={clsx(className, metadata.className, long && !expanded && styles.limited)}>
      <div className={styles.toolbar}>
        <span className={styles.filename}>{title || (language === 'bash' ? 'Terminal' : language)}</span>
        {long && <span>{lines} lines</span>}
        {long && <button type="button" aria-pressed={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? 'Fit to screen' : 'Show full height'}
        </button>}
        <WordWrapButton />
        <Copy key={code} code={code} />
      </div>
      <Content />
    </Container>
  );
}
