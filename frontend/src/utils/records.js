export const dayKey = value => {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return '';
  return [date.getFullYear(), String(date.getMonth()+1).padStart(2,'0'), String(date.getDate()).padStart(2,'0')].join('-');
};

export const recordTime = item => item.createdAtIso || item.created_at || item.createdAt;

export function filterRecords(rows, {batch, from, to, search}) {
  const term = search.trim().toLowerCase();
  return rows.filter(row => {
    if (batch && (row.batchId || 'none') !== batch) return false;
    const day = dayKey(recordTime(row));
    if ((from || to) && (!day || (from && day < from) || (to && day > to))) return false;
    return !term || [row.batchName, row.stage, row.status, row.disease, row.predictedDisease,
      row.predicted_disease, row.top_match?.name, row.context?.stage, row.note, row.top_match_name]
      .some(text => String(text || '').toLowerCase().includes(term));
  });
}

export function csvText(rows) {
  function escapeCell(value) {
    let text = String(value ?? '');
    if (/^\s*[=+@-]|^[\t\r\n]/.test(text)) text = "'" + text;
    return '"' + text.replace(/"/g, '""') + '"';
  }
  return '\uFEFF' + rows.map(row => row.map(escapeCell).join(',')).join('\r\n');
}

export function downloadCsv(name, rows) {
  const url = URL.createObjectURL(new Blob([csvText(rows)], {type:'text/csv;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'SeriSense-' + name + '-' + dayKey(new Date()) + '.csv';
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function reportRows(items) {
  return [['Date (ISO)', 'Batch', 'Batch ID', 'Module', 'Stage', 'Result', 'Confidence (%)',
    'Symptom match (%)', 'Temperature (C)', 'Humidity (%)', 'Note', 'Next check'],
    ...items.map(item => [recordTime(item), item.batchName, item.batchId, item.kind,
      item.stage || item.context?.stage, item.disease || item.status || item.predictedDisease || item.predicted_disease,
      item.confidence, item.matchPercentage ?? item.match_percentage, item.temperature, item.humidity, item.note, item.due])];
}
