import React, {useState} from 'react';
import Link from '@docusaurus/Link';
import {groups} from './topics';
import styles from './styles.module.css';

export default function DesignDirectory() {
  const [query, search] = useState('');
  const [category, select] = useState('');
  const [withCode, setWithCode] = useState(false);
  const words = query.toLowerCase().trim().split(/\s+/);
  const results = groups.filter(g => !category || category === g.name).map(({name, topics}) => ({
    name, topics: topics.filter(t => (!withCode || t[3]) && words.every(w =>
      `${name} ${t.join(' ')}`.toLowerCase().includes(w))),
  }));
  const count = results.reduce((n, g) => n + g.topics.length, 0);
  return (
    <section aria-label="Design directory" className={styles.directory}>
      <div className={styles.filters}>
        <input type="search" aria-label="Search design questions" placeholder="Search: RAG, approvals, ACP…" value={query} onChange={e => search(e.target.value)} />
        <select aria-label="Design topic" value={category} onChange={e => select(e.target.value)}>
          <option value="">All topics</option>
          {groups.map(g => <option key={g.name}>{g.name}</option>)}
        </select>
        <label><input type="checkbox" checked={withCode} onChange={e => setWithCode(e.target.checked)} /> With a project</label>
        <span role="status">{count ? `${count} ${count === 1 ? 'design' : 'designs'}` : 'No matches. Try a broader term.'}</span>
        {(category || query || withCode) && <button type="button" onClick={() => {search(''); select(''); setWithCode(false);}}>Reset</button>}
      </div>
      {results.map(g => g.topics.length > 0 && (
        <section key={g.name}>
          <h2>{g.name}</h2>
          {g.topics.map(([slug, title, question, project]) => (
            <div className={styles.row} key={slug}>
              <div><Link to={`/architecture-design/${slug}`}>{title}</Link><span>{question}</span></div>
              {project && <Link aria-label={`Build project: ${title}`} to={`/projects/${project}`}>Build project →</Link>}
            </div>
          ))}
        </section>
      ))}
    </section>
  );
}
