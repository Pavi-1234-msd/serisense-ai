import React from 'react';
import { render, screen, act, fireEvent } from '@testing-library/react';
import { LanguageProvider } from './context/LanguageContext';
import { translations, languages } from './i18n/translations';
import ClimateAdvisory from './pages/ClimateAdvisory';
import { checkClimateStatus, checkApiHealth } from './services/api';
import { getContextualLeafNotice, getConfidenceAssessment } from './services/leafAdvisories';
import { analyzeClimateVariance, INSTAR_CLIMATE_KNOWLEDGE } from './services/climateAdvisories';
import Navbar from './components/Navbar';

jest.mock('./services/api', () => ({ checkApiHealth: jest.fn(), checkClimateStatus: jest.fn() }));
jest.mock('./context/AuthContext', () => ({ useAuth: () => ({ user: null }) }));
jest.mock('react-router-dom', () => ({
  Link: ({children, to}) => <a href={to}>{children}</a>,
  useLocation: () => ({ pathname: '/' }),
  useNavigate: () => jest.fn()
}));

beforeEach(() => {
  jest.useFakeTimers();
  localStorage.clear();
  checkApiHealth.mockReset();
});
afterEach(() => jest.useRealTimers());

async function showNavbar() {
  await act(async () => {
    render(<LanguageProvider><Navbar /></LanguageProvider>);
  });
}

test('a rate limited API retries after the requested delay', async () => {
  checkApiHealth.mockRejectedValueOnce({ response: { status: 429, headers: {'retry-after': '120'} } })
    .mockResolvedValueOnce({status: 'healthy'});
  await showNavbar();
  expect(screen.getByText('Busy')).toBeTruthy();
  await act(async () => { jest.advanceTimersByTime(119999); });
  expect(checkApiHealth).toHaveBeenCalledTimes(1);
  await act(async () => { jest.advanceTimersByTime(1); });
  expect(screen.getByText('Live API')).toBeTruthy();
});

test('a degraded service leaves language and login controls available', async () => {
  checkApiHealth.mockRejectedValue({response: {status: 503}});
  await showNavbar();
  expect(screen.getByText('Limited')).toBeTruthy();
  expect(screen.getByText(/Login \/ Register/)).toBeTruthy();
  fireEvent.change(screen.getByRole('combobox'), {target: {value:'ta'}});
  expect(document.documentElement.lang).toBe('ta');
  expect(screen.getByText(translations.ta.service_degraded)).toBeTruthy();
});

test('no missing translations for home silkworm features or service states', () => {
  for (const {code} of languages) {
    for (const key of ['major_pathogens','mortality_risk','disinfection_protocol','hygiene_rules',
      'service_live','service_busy','service_checking','service_offline','service_unavailable',
      'service_degraded','history_title','profile_page_title','image_missing']) {
      expect(translations[code][key]).toBeTruthy();
    }
  }
});

test.each(['SAFE', 'WARNING', 'CRITICAL'])('climate context respects %s', climate_status => {
  const notice = getContextualLeafNotice('Disease Free leaves', {
    current_context: {rearing_stage: 'Instar 2', climate_status}
  }, 'en');
  expect(notice.contextualNotes).toHaveLength(climate_status === 'SAFE' ? 0 : 1);
  expect(notice.primaryMessage).toContain('cannot confirm');
});

test('previewing climate stages never writes an observation until submission', async () => {
  checkClimateStatus.mockResolvedValue({success:true,data:{stage:'Instar 1',temperature:27,humidity:88,status:'SAFE'}});
  render(<LanguageProvider><ClimateAdvisory /></LanguageProvider>);
  expect(screen.getByText(translations.en.reading_preview)).toBeTruthy();
  fireEvent.change(screen.getByRole('combobox'), {target:{value:'Instar 1'}});
  expect(checkClimateStatus).not.toHaveBeenCalled();
  await act(async () => {
    fireEvent.click(screen.getByRole('button',{name:translations.en.calculate_advisory}));
  });
  expect(checkClimateStatus).toHaveBeenCalledTimes(1);
  expect(screen.getByText(translations.en.reading_saved)).toBeTruthy();
  fireEvent.change(screen.getAllByRole('spinbutton')[1], {target: {value: ''}});
  expect(screen.getByText(translations.en.reading_required)).toBeTruthy();
  expect(screen.queryByText(translations.en.reading_saved)).toBeNull();
});

test.each(Object.keys(INSTAR_CLIMATE_KNOWLEDGE))('preview severity follows server limits for %s', stage => {
  const { ideal_temp_min: lo, ideal_temp_max: hi, ideal_hum_min: min, ideal_hum_max: max } = INSTAR_CLIMATE_KNOWLEDGE[stage];
  for (const [temp, humidity, status] of [[lo,min,'SAFE'], [hi,max,'SAFE'], [lo-2,min-5,'WARNING'],
    [hi+2,max+5,'WARNING'], [hi+2.1,min,'CRITICAL'], [lo-2.1,min,'CRITICAL'],
    [lo,min-5.1,'CRITICAL'], [lo,max+5.1,'CRITICAL']]) {
    expect(analyzeClimateVariance(stage, temp, humidity).overallStatus).toBe(status);
  }
});

test('confidence boundary and phase 3 text are available for all five languages', () => {
  for (const {code} of languages) {
    expect(getConfidenceAssessment(69.99, code).isLow).toBe(true);
    expect(getConfidenceAssessment(70, code).isLow).toBe(false);
    for (const key of ['reading_required','reading_saved','reading_preview','ambiguous_symptoms',
      'current_window','excluded_count','risk_unavailable','leaf_observation']) {
      expect(translations[code][key]).toBeTruthy();
    }
  }
});
