import React, {useState} from 'react';
import Mermaid from '@theme-original/Mermaid';
import type {Props} from '@theme/Mermaid';
import styles from './styles.module.css';

export default function Diagram(props: Props) {
  const [zoom, setZoom] = useState(100);
  const type = props.value.trimStart().split(/\s/)[0];
  const label = type === 'sequenceDiagram' ? 'Message sequence' :
    type.startsWith('stateDiagram') ? 'State transitions' : 'System diagram';
  return (
    <figure className={styles.frame}>
      <figcaption>
        <strong>{label}</strong>
        <button type="button" aria-label="Zoom out" disabled={zoom === 100} onClick={() => setZoom(zoom - 50)}>−</button>
        <output>{zoom}%</output>
        <button type="button" aria-label="Zoom in" disabled={zoom === 500} onClick={() => setZoom(zoom + 50)}>+</button>
        <button type="button" disabled={zoom === 100} onClick={() => setZoom(100)}>Fit</button>
      </figcaption>
      <div tabIndex={0} role="region" aria-label={`${label}, scroll to explore`} className={styles.viewport}>
        <div className={zoom > 100 ? styles.zoomed : undefined} style={{width: `${zoom}%`}}>
          <Mermaid {...props} />
        </div>
      </div>
    </figure>
  );
}
