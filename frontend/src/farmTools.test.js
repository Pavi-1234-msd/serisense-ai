import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { LanguageProvider } from './context/LanguageContext';
import { translations, languages } from './i18n/translations';
import { changeBatch, getBatches, getRecordPage, getAdminStats, getModelMetrics } from './services/api';
import BatchPanel from './components/BatchPanel';
import History from './pages/History';
import Admin from './pages/Admin';
import { filterRecords, csvText, dayKey, reportRows } from './utils/records';

jest.mock('./services/api', () => ({
  changeBatch: jest.fn(), getBatches: jest.fn(), getRecordPage: jest.fn(),
  getAdminStats: jest.fn(), getModelMetrics: jest.fn()
}));
jest.mock('react-router-dom', () => ({
  Link: ({children, to}) => <a href={to}>{children}</a>,
  useSearchParams: () => [new URLSearchParams('batch=a'), jest.fn()]
}));

const batch = {batchId:'a', batchName:'Spring', startedAt:'2026-03-01', followups:1, due:'2020-01-01'};
const row = {batchId:'a', batchName:'Spring', disease:'Leaf Rust', confidence:93, createdAtIso:'2026-04-01T12:00:00'};
const show = node => render(<LanguageProvider>{node}</LanguageProvider>);
beforeEach(() => { localStorage.clear(); jest.clearAllMocks(); });

test('start and refresh a new batch', async () => {
  const refresh = jest.fn();
  show(<BatchPanel refresh={refresh}/>);
  fireEvent.click(screen.getByText(/Start batch/));
  fireEvent.change(screen.getByLabelText('Batch name'), {target:{value:'Spring'}});
  fireEvent.click(screen.getByText('Save'));
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(changeBatch).toHaveBeenCalledWith(expect.objectContaining({name:'Spring',action:'start'}));
});

test('due dates, follow-ups and close confirmation', async () => {
  show(<BatchPanel active={batch} refresh={jest.fn()}/>);
  expect(screen.getByText(/Check due/)).toBeTruthy();
  fireEvent.click(screen.getByText('Close batch'));
  expect(changeBatch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText('Cancel'));
  fireEvent.click(screen.getByText('Log follow-up'));
  fireEvent.change(screen.getByRole('textbox'), {target:{value:'Checked again'}});
  fireEvent.click(screen.getByText('Save'));
  await waitFor(() => expect(changeBatch).toHaveBeenCalledWith({batchId:'a', action:'followup', note:'Checked again', due:''}));
});

test('inclusive local day, batch and text filters', () => {
  const filters = {batch:'a', from:'2026-04-01', to:'2026-04-01', search:'RUST'};
  expect(filterRecords([row, {...row,batchId:'b'}, {...row,createdAtIso:'2026-04-02T00:00:00'}],filters)).toEqual([row]);
  expect(filterRecords([{note:'x'}],{batch:'none', search:''})).toHaveLength(1);
  expect(dayKey('invalid')).toBe('');
});

test('CSV handles formulas, quotes, Unicode and line breaks', () => {
  const text = csvText(reportRows([{...row, kind:'followup',note:' =cmd,"விவசாயம்"\nline'}]));
  expect(text).toContain(`"' =cmd,""விவசாயம்""\nline"`);
  expect(text).not.toContain('undefined');
});

test('batch report follows pagination and does not show another batch', async () => {
  getBatches.mockResolvedValue({batches:[batch]});
  getRecordPage.mockImplementation(async (kind, cursor) => kind === 'leaf' && !cursor ?
    {history:[row,{...row,disease:'Other leaf',batchId:'b'}],next:'page'} : {history:[]});
  show(<History/>);
  expect(await screen.findByText('Leaf Rust')).toBeTruthy();
  expect(screen.queryByText('Other leaf')).toBeNull();
  fireEvent.click(screen.getByText('Load older records'));
  await waitFor(() => expect(screen.queryByText('Load older records')).toBeNull());
  expect(getRecordPage).toHaveBeenCalledWith('leaf','page');
});

test('admin summary presents aggregated counts', async () => {
  getAdminStats.mockResolvedValue({success:true, stats:{active_batches:3, closed_batches:4,total_followups:5,
    leaf_classes:{'Leaf Rust':8},climate_statuses:{SAFE:6},symptom_matches:{}},recent_farmers:[]});
  getModelMetrics.mockResolvedValue({success:false});
  show(<Admin/>);
  expect(await screen.findByText('Farm activity')).toBeTruthy();
  expect(screen.getByText('Download summary CSV')).toBeTruthy();
  expect(screen.getByText('Leaf Rust')).toBeTruthy();
});

test('batch and filter labels are translated', () => {
  for (const {code} of languages) {
    for (const key of ['batch','batch_name','batch_hint','followups','close_batch','export_all','next_check','page_hint','older']) {
      expect(translations[code][key]).toBeTruthy();
    }
  }
});
