const test = require('node:test');
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { resolve } = require('node:path');
const { pathToFileURL } = require('node:url');
// Projection examples. Keep web-only tests independent of backend and contract artifacts.
const historyFixture = {
  version: 'LIO-trip-history.4',
  conversation_id: 'lio-dialogue-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
  next_before: '2',
  current: {
    version: 'LIO-trip-card.3',
    trip_id: 'trip-1',
    trip_version: 3,
    title: 'Beijing',
    days: [
      { day_index: 1, items: [{ label: 'Museum', start_time: '14:00', end_time: '15:00' }] },
      { day_index: 2, items: [] },
      { day_index: 3, items: [] },
    ],
  },
  history: [
    {
      version: 'LIO-trip-card.2',
      trip_id: 'trip-1',
      trip_version: 2,
      title: 'Earlier trip',
      calendar: null,
      days: [],
    },
  ],
};
const docFixture = {
  content_version: 'structured.4',
  title: 'Beijing',
  days: [{ day_index: 1, date: null }],
  items: [
    {
      text: 'Museum',
      place: { state: 'unconfirmed' },
      fixed: { value: false },
      schedule: {
        start: { day_index: 1, time: { value: null } },
        end: { day_index: 1, time: { value: null } },
      },
    },
  ],
};
const modulePromise = import(pathToFileURL(resolve(__dirname, '../web/chat/journey.js')).href);

test('reads the App card and earlier immutable versions only in their conversation', async () => {
  const { readTripPage } = await modulePromise;
  const page = readTripPage(historyFixture, historyFixture.conversation_id);
  assert.equal(page.current.days.length, 3);
  assert.deepEqual(page.current.days[1].items, []);
  assert.equal(page.history[0].calendar, null);
  assert.throws(() => readTripPage(historyFixture, 'different-chat'));
  assert.throws(() =>
    readTripPage(
      { ...historyFixture, history: [{ ...page.history[0], trip_id: 'other' }] },
      historyFixture.conversation_id,
    ),
  );
});

test('account journey must match the hashed Trip content before it can be displayed', async () => {
  const { readProposals } = await modulePromise;
  const { execFileSync } = require('node:child_process');
  const canonical = execFileSync(
    'python3',
    [
      '-c',
      'import json,sys;sys.stdout.buffer.write(json.dumps(json.load(sys.stdin), ensure_ascii=False,sort_keys=True,separators=(",",":")).encode())',
    ],
    { input: JSON.stringify(docFixture) },
  );
  const response = {
    version: 'journey.1',
    journey: { state: 'active', journey_id: 'j-1' },
    proposals: [],
    trip: {
      trip_id: 't',
      version: 1,
      content_sha256: createHash('sha256').update(canonical).digest('hex'),
      content: docFixture,
    },
  };
  const result = await readProposals(response, 'en');
  assert.match(result.trip.days[0].items[0].label, /^Unconfirmed place/);
  await assert.rejects(
    readProposals(
      { ...response, trip: { ...response.trip, content: { ...docFixture, title: 'Changed' } } },
      'en',
    ),
  );
});

test('the traveler can only approve a fresh signed diff covering all requested operations', async () => {
  const { readConfirmation, describeDiff } = await modulePromise;
  const proposal = { ref: 'p', ids: [0, 1] };
  const diff = [
    {
      op: 0,
      kind: 'move_item',
      before: { day: 1, time: null, name: 'Temple' },
      after: { day: 2, time: '12:00', name: 'Temple' },
      marks: ['user'],
    },
    { op: 1, kind: 'rename_trip', before: 'Beijing', after: 'Beijing in spring' },
  ];
  const reply = { confirmation: 'jc1.proof', expires_at: new Date(Date.now() + 60000).toISOString(), diff };
  assert.equal(readConfirmation(reply, proposal, 'en'), reply);
  assert.match(describeDiff(diff[0], 'en').notes[0], /placed/);
  for (const broken of [
    { confirmation: 'tc1.wrong' },
    { expires_at: '2000-01-01T00:00:00Z' },
    { diff: diff.slice(1) },
    { diff: [diff[0], { ...diff[1], kind: 'unknown' }] },
  ])
    assert.throws(() => readConfirmation({ ...reply, ...broken }, proposal, 'en'));
});
