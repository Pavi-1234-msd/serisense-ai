import { initializeProfile } from './AuthContext';
import { runTransaction } from 'firebase/firestore';

jest.mock('../firebase', () => ({db: {}}));
jest.mock('firebase/auth', () => ({}));
jest.mock('firebase/firestore', () => ({runTransaction: jest.fn()}));

const profile = {uid:'farmer', role:'farmer', email:'test@example.com', createdAt:123, full_name:'New name'};

test.each([false,true])('registration preserves identity if an observer won the race (%s)', async exists => {
  const old = {...profile, createdAt:100, full_name:'Farmer'};
  const tx = {get: async () => ({exists:()=>exists, data:()=>old}), set:jest.fn(), update:jest.fn()};
  runTransaction.mockImplementation((db, run) => run(tx));
  const result = await initializeProfile('ref', profile, true);
  if (exists) {
    expect(tx.update).toHaveBeenCalledWith('ref',{full_name:'New name'});
    expect(result.createdAt).toBe(100);
  } else {
    expect(tx.set).toHaveBeenCalledWith('ref',profile);
  }
  expect(result.full_name).toBe('New name');
  await initializeProfile('ref', profile);
  expect(tx.update).toHaveBeenCalledTimes(exists ? 1 : 0);
});
