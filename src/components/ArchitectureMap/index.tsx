import React, {useState} from 'react';
import styles from './styles.module.css';

const layers = [
  ['Entry point', 'triage/__main__.py', 'Bind the verified tenant and wire the inventory adapter. The example uses a fixed tenant and synthetic alerts.'],
  ['Application', 'triage/application.py', 'Reject an alert outside the assigned tenant before any lookup. Request only the asset criticality, not its full record.'],
  ['Domain policy', 'triage/domain.py', 'Only a low severity alert with confirmed noncritical status belongs in the standard queue. Unknown evidence requires human review.'],
  ['Inventory adapter', 'triage/adapters.py', 'Use the tenant and asset together as the key. The application owns the Inventory interface; this implementation can be replaced.'],
];
const cases = [
  ['A17 · Billing', 'critical', 'Urgent', 'A low-severity alert concerns a critical service. Escalate to the urgent queue.'],
  ['A18 · Unknown', 'not found', 'Manual review', 'No record is not the same as a noncritical asset. Preserve the alert for an analyst.'],
  ['A19 · Demo', 'noncritical', 'Standard', 'Both conditions are satisfied. The alert still goes to an analyst, never to automatic closure.'],
];

export default function ArchitectureMap() {
  const [selected, select] = useState(0);
  const [layer, inspect] = useState(1);
  const [, evidence, queue, explanation] = cases[selected];
  return (
    <figure className={styles.map}>
      <figcaption>Inside a security operations assistant</figcaption>
      <div className={styles.options} role="group" aria-label="Select a sample alert">
        {cases.map(([label], i) => <button type="button" key={label} aria-pressed={selected === i} onClick={() => select(i)}>{label}</button>)}
      </div>
      <div className={styles.grid}>
        {layers.map(([name, path], i) => (
          <button type="button" key={path} aria-pressed={layer === i} onClick={() => inspect(i)}>
            <small>{['01 · Input', '02 · Check scope', '04 · Decide', '03 · Read only'][i]}</small>
            <strong>{name}</strong>
            <span>{['north / low', 'tenant matches', queue, evidence][i]}</span>
          </button>
        ))}
      </div>
      <div aria-live="polite">
        <p><strong>{queue}.</strong> {explanation}</p>
        <code>{layers[layer][1]}</code> {layers[layer][2]}
      </div>
    </figure>
  );
}
