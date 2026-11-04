import { describe, expect, it } from 'vitest';
import { marketStatus } from '../market';
import type { MarketData } from '@/types';

const now = Date.parse('2026-11-04T16:00:00Z');
describe('overview and monitoring freshness contract', () => {
  it.each([
    [0, 'real'], [86399, 'real'], [86400, 'real'], [86400.001, 'stale'],
    [2 * 86400, 'stale'], [4 * 86400, 'stale'], [5 * 86400, 'stale'],
    [-60, 'real'], [-60.001, 'stale'], [-299, 'stale'],
  ])('age %s seconds yields %s', (age, status) => {
    const quote = {price: 100, data_available: true, is_demo: false,
      source: {provider: 'tencent'}, market_time: new Date(now - Number(age)*1000).toISOString(),
      last_updated: new Date(now).toISOString()} as MarketData;
    expect(marketStatus(quote, null, now)).toBe(status);
  });
});
