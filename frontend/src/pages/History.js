import React, { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useLanguage } from '../context/LanguageContext';
import { getBatches, getRecordPage } from '../services/api';
import { downloadCsv, filterRecords, recordTime, reportRows } from '../utils/records';
import '../components/FarmTools.css';
import './History.css';

const kinds = ['leaf', 'climate', 'silkworm', 'followup'];

function History() {
  const { t } = useLanguage();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = kinds.includes(searchParams.get('tab')) ? searchParams.get('tab') : 'leaf';
  const batch = searchParams.get('batch') || '';
  const [batches, setBatches] = useState([]);
  const [pages, setPages] = useState({});
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');

  useEffect(() => {
    let cancelled = false;
    Promise.all([getBatches(), ...kinds.map(kind => getRecordPage(kind))])
      .then(([response, ...results]) => {
        if (cancelled) return;
        setBatches(response.batches);
        setPages(Object.fromEntries(kinds.map((kind, i) => [kind, results[i]])));
      })
      .catch(() => { if (!cancelled) setFailed(true); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  const handleTabChange = tab => setSearchParams({ tab, batch });
  const filters = { batch, from, to, search: searchTerm };
  const visible = kind => filterRecords(pages[kind]?.history || [], filters);
  const [leafHistory, climateHistory, silkwormHistory, followups] = kinds.map(visible);
  const invalid = from && to && from > to;

  async function loadOrExport(exporting) {
    setBusy(true);
    setError(false);
    try {
      if (!exporting) {
        const previous = pages[activeTab];
        const page = await getRecordPage(activeTab, previous.next);
        setPages(current => ({ ...current, [activeTab]: { ...page, history: previous.history.concat(page.history) } }));
        return;
      }
      const groups = await Promise.all(kinds.map(async kind => {
        let page = pages[kind];
        const rows = [];
        while (page) {
          for (const row of filterRecords(page.history, filters)) rows.push({ ...row, kind });
          page = page.next ? await getRecordPage(kind, page.next) : null;
        }
        return rows;
      }));
      const sorted = groups.flat().sort((a,b) => new Date(recordTime(b)) - new Date(recordTime(a)));
      downloadCsv('farm', reportRows(sorted));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  const formatDate = (dateVal) => {
    if (!dateVal) return 'Recently';
    try {
      return new Date(dateVal).toLocaleString();
    } catch (e) {
      return String(dateVal);
    }
  };

  if (failed) return <div className="history-container" role="alert">{t('history_failed')}</div>;

  return (
    <div className="history-container">
      <div className="history-header">
        <h1>📜 {t('history_title') || 'Activity & Prediction History'}</h1>
        <p>{t('history_sub') || 'All recorded scans, climate checks, and silkworm diagnoses saved in your Cloud Firestore account database.'}</p>
      </div>

      {/* Tabs & Search Header */}
      <div className="history-controls">
        <div className="tab-buttons">
          <button 
            className={`tab-btn ${activeTab === 'leaf' ? 'active' : ''}`}
            onClick={() => handleTabChange('leaf')}
          >
            🌿 {t('tab_leaf_scans') || 'Leaf Scans'} ({leafHistory.length})
          </button>
          <button 
            className={`tab-btn ${activeTab === 'climate' ? 'active' : ''}`}
            onClick={() => handleTabChange('climate')}
          >
            🌡️ {t('tab_climate_checks') || 'Climate Checks'} ({climateHistory.length})
          </button>
          <button 
            className={`tab-btn ${activeTab === 'silkworm' ? 'active' : ''}`}
            onClick={() => handleTabChange('silkworm')}
          >
            🐛 {t('tab_silkworm_diagnoses') || 'Silkworm Diagnoses'} ({silkwormHistory.length})
          </button>
          <button className={activeTab === 'followup' ? 'tab-btn active' : 'tab-btn'} onClick={() => handleTabChange('followup')}>
            {t('followups')} ({followups.length})
          </button>
        </div>

        <div className="search-box">
          <input
            type="text"
            placeholder={t('search_records_ph') || 'Search records...'}
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />
        </div>
      </div>

      <section className="farm-tools">
        <div className="farm-tools-row farm-form">
          <label>{t('batch')}
            <select value={batch} onChange={e => setSearchParams({tab: activeTab, batch:e.target.value})}>
              <option value="">{t('all_batches')}</option>
              <option value="none">{t('unassigned')}</option>
              {batches.map(row => <option key={row.batchId} value={row.batchId}>
                {row.batchName} · {formatDate(row.startedAt)}
              </option>)}
            </select>
          </label>
          <label>{t('date_from')}<input type="date" value={from} onChange={e => setFrom(e.target.value)} /></label>
          <label>{t('date_to')}<input type="date" value={to} onChange={e => setTo(e.target.value)} /></label>
          <button disabled={busy || loading || !!invalid} onClick={() => loadOrExport(true)}>{t('export_all')}</button>
        </div>
        {invalid && <p role="alert">{t('date_error')}</p>}
        {error && <p role="alert">{t('history_failed')}</p>}
        {pages[activeTab]?.next && <div className="farm-tools-row farm-form">
          <p>{t('page_hint')}</p>
          <button className="secondary" disabled={busy} onClick={() => loadOrExport(false)}>{t('older')}</button>
        </div>}
      </section>

      {/* Content Area */}
      {loading ? (
        <div className="loading-state">{t('loading_history') || 'Loading history records from Firestore...'}</div>
      ) : (
        <div className="tab-content">
          {activeTab === 'followup' && (
            <div className="records-grid">
              {!followups.length && <p className="empty-history">{t('no_notes')}</p>}
              {followups.map(item => <article className="history-card" key={item.id}>
                <strong className="batch-caption">{item.batchName}</strong>
                <p className="record-date">{formatDate(recordTime(item))}</p>
                <p style={{whiteSpace:'pre-wrap', overflowWrap:'anywhere'}}>{item.note}</p>
                {item.due && <p>{t('next_check')} · {item.due}</p>}
              </article>)}
            </div>
          )}
          {/* Leaf Predictions Tab */}
          {activeTab === 'leaf' && (
            <div className="records-grid">
              {leafHistory.length === 0 ? (
                <div className="empty-history">No leaf prediction history found.</div>
              ) : (
                leafHistory.map((item, idx) => (
                  <div key={item.id || item.predictionId || idx} className="history-card">
                    <div className="card-top">
                      <span className="disease-badge">{item.disease}</span>
                      <span className="confidence-badge">{item.confidence}% {t('match_pct').replace('%', '').trim()}</span>
                    </div>
                    <p className="record-date">📅 {formatDate(recordTime(item))}</p>
                    <p className="batch-caption">{item.batchName || t('unassigned')}</p>
                    {item.report?.chemical && (
                      <div className="report-snippet">
                        <p><strong>{t('treatment_guidance_lbl') || 'Treatment Guidance'}:</strong></p>
                        <p>{item.report.chemical} — {item.report.dosage}</p>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          )}

          {/* Climate Checks Tab */}
          {activeTab === 'climate' && (
            <div className="records-grid">
              {climateHistory.length === 0 ? (
                <div className="empty-history">No climate check records found.</div>
              ) : (
                climateHistory.map((item, idx) => (
                  <div key={item.id || item.checkId || idx} className="history-card">
                    <div className="card-top">
                      <span className="stage-badge">{item.stage}</span>
                      <span className={`status-badge ${(item.status || '').toLowerCase()}`}>{item.status}</span>
                    </div>
                    <p className="record-date">📅 {formatDate(recordTime(item))}</p>
                    <p className="batch-caption">{item.batchName || t('unassigned')}</p>
                    <div className="climate-metrics">
                      <span>🌡️ Temp: <strong>{item.temperature}°C</strong></span>
                      <span>💧 Humidity: <strong>{item.humidity}%</strong></span>
                    </div>
                    {(item.temperature_correction || item.temp_correction) && (
                      <p className="action-step">
                        <strong>{t('action_label') || 'Action'}:</strong> {item.temperature_correction || item.temp_correction}
                      </p>
                    )}
                  </div>
                ))
              )}
            </div>
          )}

          {/* Silkworm Diagnoses Tab */}
          {activeTab === 'silkworm' && (
            <div className="records-grid">
              {silkwormHistory.length === 0 ? (
                <div className="empty-history">No silkworm diagnosis records found.</div>
              ) : (
                silkwormHistory.map((item, idx) => {
                  const diseaseName = item.predicted_disease || item.disease || item.top_match?.name || 'Unknown';
                  const matchPct = item.match_percentage || item.confidence || item.top_match?.match_percentage || 0;
                  const symCount = item.selected_symptoms?.length || item.selectedSymptoms?.length || 0;
                  return (
                    <div key={item.id || item.diagnosisId || idx} className="history-card">
                      <div className="card-top">
                        <span className="disease-badge">{diseaseName}</span>
                        <span className="confidence-badge">{matchPct}% {t('match_pct').replace('%', '').trim()}</span>
                      </div>
                      <p className="record-date">📅 {formatDate(recordTime(item))}</p>
                    <p className="batch-caption">{item.batchName || t('unassigned')}</p>
                      <p><strong>{t('symptoms_matched_lbl') || 'Symptoms Matched'}:</strong> {symCount}</p>
                    </div>
                  );
                })
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default History;

