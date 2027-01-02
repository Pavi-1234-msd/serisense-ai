import React from 'react';
import { render, screen } from '@testing-library/react';
import Admin from './pages/Admin';
import { validateIsLeafImage } from './utils/imageValidator';
import { languages, translations } from './i18n/translations';
import { getAdminStats, getModelMetrics } from './services/api';

jest.mock('./services/api', () => ({ getAdminStats: jest.fn(), getModelMetrics: jest.fn() }));

test('yellow foliage reaches the backend while blue images are rejected', async () => {
  const ImageClass = window.Image;
  window.Image = class { set src(value) { this.onload(); } };
  const canvas = jest.spyOn(HTMLCanvasElement.prototype, 'getContext');
  try {
    for (const [rgb, expected] of [[[220, 200, 140], true], [[20, 35, 200], false]]) {
      const data = Array(10000).fill([...rgb, 255]).flat();
      canvas.mockReturnValue({ drawImage: jest.fn(), getImageData: () => ({ data }) });
      expect((await validateIsLeafImage(new Blob(['photo']))).isLeaf).toBe(expected);
    }
  } finally {
    window.Image = ImageClass;
    canvas.mockRestore();
  }
});

test('all language choices offer a retake without asserting a species', () => {
  for (const { code } of languages) {
    expect(translations[code].invalid_image_title).toBeTruthy();
    expect(translations[code].leaf_retake).toBeTruthy();
  }
});

test('unverified scores and matrix entries stay hidden even during a rolling deploy', async () => {
  getAdminStats.mockResolvedValue({ success: true, stats: {} });
  getModelMetrics.mockResolvedValue({ success: true, metrics: {
    verified: false, performance: { accuracy: 90.3 }, dataset_breakdown: { 'Disease Free': 440 },
    confusion_matrix: { labels: ['Leaf Rust'], matrix: [[123]] }
  } });
  render(<Admin />);
  expect(await screen.findByRole('status')).toBeTruthy();
  expect(screen.queryByText('90.3%')).toBeNull();
  expect(screen.queryByText('123')).toBeNull();
  expect(screen.getByText('440')).toBeTruthy();
});
