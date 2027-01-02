import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useLanguage } from '../context/LanguageContext';
import { changeBatch } from '../services/api';
import { dayKey } from '../utils/records';
import './FarmTools.css';

export default function BatchPanel({ active, refresh }) {
  const { t } = useLanguage();
  const [mode, setMode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const due = active?.due;
  const overdue = due && due <= dayKey(new Date());
  function open(action) {
    setMode(action);
    setError('');
  }

  async function save(event) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    try {
      await changeBatch({ action: mode, batchId: active?.batchId, ...Object.fromEntries(form) });
      open('');
      await refresh();
    } catch (err) {
      if (err.response?.status === 409) {
        await refresh();
      } else {
        setError(t('batch_failed'));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="farm-tools" aria-label={t('batch')}>
      <div className="farm-tools-row">
        <div className="farm-tools-heading">
          <small>{t('batch')}</small>
          <h2>{active?.batchName || t('no_batch')}</h2>
          <p>{active ? new Date(active.startedAt).toLocaleDateString() + ' · ' + t('followups') + ' ' + active.followups : t('batch_hint')}</p>
        </div>
        {due && <strong className={overdue ? 'farm-due now' : 'farm-due'}>{t(overdue ? 'due_now' : 'next_check')} · {due}</strong>}
        {!mode && (active ? <>
          <Link to={'/history?batch=' + active.batchId}>{t('batch_report')}</Link>
          <button type="button" onClick={() => open('followup')}>{t('add_note')}</button>
          <button type="button" className="secondary" onClick={() => open('close')}>{t('close_batch')}</button>
        </> : <button type="button" onClick={() => open('start')}>+ {t('start_batch')}</button>)}
      </div>
      {active?.lastNote && <p className="farm-note">{active.lastNote}</p>}
      {mode && <form className="farm-tools-row farm-form" onSubmit={save} key={mode}>
        {mode === 'close' ? <p>{t('close_hint')}</p> : <>
          {mode === 'start' ?
            <label>{t('batch_name')}<input name="name" required maxLength={60} pattern=".*\S.*" /></label> :
            <label>{t('note')}<textarea name="note" required rows={2} maxLength={500} /></label>}
          <label>{t('next_check')}<input type="date" name="due" min={dayKey(new Date())}/></label>
        </>}
        <button disabled={busy} type="submit">{t(mode === 'close' ? 'close_batch' : 'batch_save')}</button>
        <button type="button" disabled={busy} className="secondary" onClick={() => open('')}>{t('batch_cancel')}</button>
      </form>}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
