import React, {useState, type ReactNode} from 'react';
import styles from './styles.module.css';

type Stage = [owner: string, action: string, evidence: string, trace?: string];

type Props = {
  title: string;
  stages: Stage[];
  failure: string;
  recovery: string;
};

export default function DesignFlow({title, stages, failure, recovery}: Props): ReactNode {
  const [step, setStep] = useState(0);
  const interactive = stages.every(stage => stage[3]);
  return (
    <figure className={styles.flow}>
      <figcaption>{title}</figcaption>
      <ol>
        {stages.map(([owner, action, evidence], index) => (
          <li key={owner} className={interactive && step === index ? styles.active : undefined}>
            {interactive ? (
              <button type="button" aria-pressed={step === index} onClick={() => setStep(index)}>
                {index + 1} · {owner}
              </button>
            ) : <strong>{index + 1} · {owner}</strong>}
            <span>{action}</span>
            <small>{evidence}</small>
          </li>
        ))}
      </ol>
      {interactive && (
        <div className={styles.trace}>
          <p aria-live="polite"><strong>Step {step + 1} of {stages.length} · {stages[step][0]}:</strong> {stages[step][3]}</p>
          <button type="button" onClick={() => setStep((step + 1) % stages.length)}>
            {step === stages.length - 1 ? 'Replay' : 'Next step →'}
          </button>
        </div>
      )}
      <details>
        <summary>Failure drill: {failure}</summary>
        <p>{recovery}</p>
      </details>
    </figure>
  );
}
