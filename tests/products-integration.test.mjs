import test from 'node:test';
import assert from 'node:assert/strict';
import { Client } from '@modelcontextprotocol/client';
import { StdioClientTransport } from '@modelcontextprotocol/client/stdio';
import { fileURLToPath } from 'node:url';
import { mkdtemp, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
async function client(t, fixture = false, { unknown = false, scenario = '' } = {}) {
  const dir = await mkdtemp(join(tmpdir(), 'cyclo-products-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const config = join(dir, 'operator.json');
  await writeFile(
    config,
    JSON.stringify({
      allowPortDiscovery: true,
      buses: { bench: { port: '/MOCK-ONLY', allowScan: true, allowConfigure: true } },
      targets: unknown
        ? {}
        : {
            synthetic: {
              port: '/MOCK-ONLY',
              model: 1200,
              firmware: 52,
              id: 1,
              baud: 57600,
              isolatedBus: true,
              allowScan: true,
              allowConfigure: true,
            },
          },
    }),
  );
  const path = fixture ? './products-fixture.mjs' : '../modules/dynamixel/server.mjs';
  const c = new Client({ name: 'offline-products-test', version: '0.4.0' });
  const transport = new StdioClientTransport({
    command: process.execPath,
    args: [fileURLToPath(new URL(path, import.meta.url))],
    stderr: 'pipe',
    env: {
      CYCLO_PRODUCTS_ENABLE_HARDWARE: fixture ? '1' : '0',
      CYCLO_PRODUCTS_CONFIG: config,
      CYCLO_TEST_SCENARIO: scenario,
    },
  });
  let stderr = '';
  transport.stderr.on('data', (b) => (stderr += b));
  t.after(async () => {
    await c.close();
    assert.equal(stderr, '');
  });
  await c.connect(transport);
  await c.listTools();
  return c;
}
test('default stdio: official routes/registry work; discovery and execution stay blocked', async (t) => {
  const c = await client(t);
  const tools = (await c.listTools()).tools.map((t) => t.name).sort();
  assert.deepEqual(
    tools,
    [
      'cyclo_mimic',
      'robotis_code',
      'robotis_sources',
      'dynamixel_registry',
      'dynamixel_ping',
      'dynamixel_read_raw',
      'dynamixel_ports',
      'dynamixel_scan',
      'dynamixel_write_many',
      'dynamixel_select',
      'dynamixel_select_many',
      'dynamixel_swap_ids',
      'dynamixel_targets',
      'dynamixel_models',
      'dynamixel_manual',
      'dynamixel_table',
      'dynamixel_read',
      'dynamixel_read_many',
      'dynamixel_write',
    ].sort(),
  );
  for (const query of [
    'current-based position',
    'cascade',
    'OMY',
    'TurtleBot3',
    'Zenoh',
    'dynamixel_hardware_interface',
    'ENGINEER',
    'cyclo_control',
    'physical_ai_tools',
  ]) {
    const r = await c.callTool({ name: 'robotis_sources', arguments: { query } });
    assert.ok(r.structuredContent.sources.length > 0, query);
    assert.equal(r.structuredContent.completePortfolio, false);
  }
  const retired = await c.callTool({ name: 'robotis_sources', arguments: { query: 'emanual' } });
  assert.deepEqual(retired.structuredContent.sources, []);
  const search = async (query) => {
    const result = await c.callTool({ name: 'robotis_sources', arguments: { query } });
    return result.structuredContent.sources;
  };
  const protocol = await search('  dynamixel   PROTOCOL 2.0 ');
  assert.equal(protocol[0].url, 'https://docs.robotis.com/docs/dxl/protocol/protocol2');
  assert.equal(protocol.length, 12);
  assert.equal(new Set(protocol.map((source) => source.url.replace(/\/$/, ''))).size, 12);
  for (const [query, id, coverage, path] of [
    ['GMR', 'k1-gmr', 'unsupported', 'motion_generation_retargeting/gmr'],
    ['nav-ef6946679235', 'k1-gmr', 'unsupported', 'motion_generation_retargeting/gmr'],
    [
      'DYNAMIXEL-Q and Impedance Control',
      'k1-impedance',
      'guidance',
      'development_guide/dynamixel_q_impedance_control',
    ],
  ]) {
    const results = await search(query);
    const url = 'https://docs.robotis.com/docs/systems/aisapiens/' + path;
    assert.equal(results[0].url.replace(/\/$/, ''), url, query);
    assert.equal(results.filter((s) => s.url.replace(/\/$/, '') === url).length, 1, query);
    assert.equal(results[0].id, id, query);
    assert.equal(results[0].coverage, coverage, query);
  }
  const gripper = await search('RH-P12-RN-UR');
  assert.deepEqual(
    gripper.map((source) => source.url),
    ['https://docs.robotis.com/docs/systems/rh_p12_rn/rh_p12_rn_ur'],
  );
  const motor = await search('XM430-W350');
  assert.ok(
    motor.some(
      (source) =>
        source.url.startsWith('https://github.com/ROBOTIS-GIT/docs/blob/') &&
        source.url.endsWith('/xm430-w350.mdx'),
    ),
  );
  assert.ok(
    motor.some(
      (source) =>
        source.url ===
        'https://docs.robotis.com/docs/dxl/model_reference/x_series/xm_series/xm430-w350',
    ),
  );
  for (const [catalogId, query, mask] of [
    ['x_series/xl_series/xl430-w250', 'Startup Configuration', 3],
    ['x_series/xm_series/xm540-w150', 'Drive Mode', 15],
    ['x_series/xm_series/xm540-w270', 'Drive Mode', 15],
  ]) {
    const table = await c.callTool({ name: 'dynamixel_table', arguments: { catalogId, query } });
    const item = table.structuredContent.items[0];
    assert.equal(item.write.allowedMask, mask);
    assert.equal(item.access, 'RW');
    assert.ok(item.write.sources.some((s) => s.repository === 'ROBOTIS-GIT/docs'));
    assert.ok(item.write.sources.every((s) => !s.url?.includes('/emanual/')));
  }
  const unknown = await c.callTool({
    name: 'robotis_sources',
    arguments: { query: 'nonexistent-product-xyz' },
  });
  assert.equal(unknown.structuredContent.sources.length, 0);
  const registry = await c.callTool({ name: 'dynamixel_registry', arguments: {} });
  assert.equal(registry.structuredContent.hardwareEnabled, false);
  const plan = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', item: 'ID', value: 7 },
  });
  assert.equal(plan.structuredContent.executed, false);
  assert.ok(plan.structuredContent.pending.includes('documented item preconditions'));
  for (const [name, args] of [
    ['dynamixel_ports', { confirmed: true }],
    [
      'dynamixel_scan',
      {
        target: 'synthetic',
        ids: [1],
        protocols: [2],
        bauds: [57600],
        dryRun: false,
        confirmed: true,
      },
    ],
    [
      'dynamixel_write',
      { target: 'synthetic', item: 'LED', value: 1, dryRun: false, confirmed: true },
    ],
  ]) {
    const r = await c.callTool({ name, arguments: args });
    assert.equal(r.isError, true);
    assert.match(r.content[0].text, /disabled/);
  }
  const raw = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', changes: { address: 64, value: 1 } },
  });
  assert.equal(raw.isError, true);
});
test('injected mock stdio: bounded scan, LED and new-ID readback', async (t) => {
  const c = await client(t, true);
  const ports = await c.callTool({ name: 'dynamixel_ports', arguments: { confirmed: true } });
  assert.equal(ports.structuredContent.ports[0].path, '/MOCK-ONLY');
  const scan = await c.callTool({
    name: 'dynamixel_scan',
    arguments: {
      target: 'synthetic',
      ids: [1, 2],
      protocols: [2],
      bauds: [57600, 1000000],
      dryRun: false,
      confirmed: true,
    },
  });
  assert.equal(scan.structuredContent.devices.length, 1);
  assert.equal(scan.structuredContent.complete, true);
  const led = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', item: 'LED', value: 1, dryRun: false, confirmed: true },
  });
  assert.equal(led.structuredContent.outcome, 'verified');
  assert.equal(led.structuredContent.busReservationReleased, true);
  const id = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', item: 'ID', value: 7, dryRun: false, confirmed: true },
  });
  assert.equal(id.structuredContent.outcome, 'verified');
  assert.equal(id.structuredContent.location.id, 7);
  const next = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', item: 'LED', value: 0, dryRun: false, confirmed: true },
  });
  assert.equal(next.structuredContent.outcome, 'verified');
  assert.equal(next.structuredContent.location.id, 7);
});
test('scan advertises and enforces replacement of session observations', async (t) => {
  const c = await client(t, true, { unknown: true });
  const { tools } = await c.listTools();
  const { annotations } = tools.find((tool) => tool.name === 'dynamixel_scan');
  assert.equal(annotations.readOnlyHint, false);
  assert.equal(annotations.idempotentHint, false);
  assert.equal(annotations.destructiveHint, true);

  const scan = (dryRun) =>
    c.callTool({
      name: 'dynamixel_scan',
      arguments: {
        bus: 'bench',
        ids: [1],
        protocols: [2],
        bauds: [57600],
        dryRun,
        confirmed: true,
      },
    });
  const select = ({ scanId, candidates }) =>
    c.callTool({
      name: 'dynamixel_select',
      arguments: { scanId, candidateId: candidates[0].candidateId, name: 'motor', confirmed: true },
    });

  const first = (await scan(false)).structuredContent;
  const second = (await scan(false)).structuredContent;
  assert.notEqual(second.scanId, first.scanId);
  const stale = await select(first);
  assert.equal(stale.isError, true);
  assert.match(stale.structuredContent.error, /Scan observation expired/);
  assert.equal((await scan(true)).structuredContent.executed, false);
  assert.equal((await select(second)).structuredContent.target.id, 1);
});
test('novice stdio: unknown identity -> bounded scan -> confirmed selection -> ID/baud changes -> reuse', async (t) => {
  const c = await client(t, true, { unknown: true });
  const call = (name, args) => c.callTool({ name, arguments: args });
  const plan = await call('dynamixel_scan', {
    bus: 'bench',
    ids: [1, 2],
    protocols: [2],
    bauds: [57600],
  });
  assert.equal(plan.structuredContent.executed, false);
  assert.deepEqual((await call('dynamixel_targets', {})).structuredContent.targets, []);
  const result = await call('dynamixel_scan', {
    bus: 'bench',
    ids: [1, 2],
    protocols: [2],
    bauds: [57600],
    dryRun: false,
    confirmed: true,
  });
  const { scanId, candidates } = result.structuredContent;
  assert.equal(candidates.length, 1);
  const choice = {
    scanId,
    candidateId: candidates[0].candidateId,
    name: 'motor',
    confirmed: true,
    isolatedBus: true,
  };
  const missing = await call('dynamixel_select', { ...choice, confirmed: false });
  assert.equal(missing.isError, true);
  const selected = await call('dynamixel_select', choice);
  assert.equal(selected.structuredContent.target.id, 1);
  await call('dynamixel_write', { target: 'motor', item: 'ID', value: 7 });
  assert.equal(
    (await call('dynamixel_targets', {})).structuredContent.targets[0].id,
    1,
    'dry run must not move target',
  );
  const changed = await call('dynamixel_write', {
    target: 'motor',
    item: 'ID',
    value: 7,
    dryRun: false,
    confirmed: true,
  });
  assert.equal(changed.structuredContent.sessionTarget.id, 7);
  const baud = await call('dynamixel_write', {
    target: 'motor',
    item: 'Baud Rate',
    value: 3,
    dryRun: false,
    confirmed: true,
  });
  assert.equal(baud.structuredContent.sessionTarget.baud, 1000000);
  const led = await call('dynamixel_write', {
    target: 'motor',
    item: 'LED',
    value: 1,
    dryRun: false,
    confirmed: true,
  });
  assert.equal(led.structuredContent.outcome, 'verified');
  assert.deepEqual(led.structuredContent.location, { id: 7, baud: 1000000, protocol: 2 });
  assert.equal(
    (await call('dynamixel_select', choice)).isError,
    true,
    'old observation cannot be reused',
  );
});
for (const scenario of ['none', 'multiple', 'unsupported'])
  test(`novice ${scenario} discovery never silently configures`, async (t) => {
    const c = await client(t, true, { unknown: true, scenario });
    const r = await c.callTool({
      name: 'dynamixel_scan',
      arguments: {
        bus: 'bench',
        ids: [1, 2],
        protocols: [2],
        bauds: [57600],
        dryRun: false,
        confirmed: true,
      },
    });
    const { scanId, candidates } = r.structuredContent;
    assert.equal(candidates.length, scenario === 'none' ? 0 : scenario === 'multiple' ? 2 : 1);
    const selected = await c.callTool({
      name: 'dynamixel_select',
      arguments: {
        scanId,
        candidateId: candidates[0]?.candidateId ?? 'absent',
        name: 'motor',
        confirmed: true,
        isolatedBus: true,
      },
    });
    if (scenario === 'multiple') {
      assert.equal(selected.isError, undefined);
      assert.equal(selected.structuredContent.target.id, 1);
    } else {
      assert.equal(selected.isError, true);
      assert.deepEqual(
        (await c.callTool({ name: 'dynamixel_targets', arguments: {} })).structuredContent.targets,
        [],
      );
    }
  });
test('uncertain stdio write locks target and blocks subsequent write', async (t) => {
  const c = await client(t, true, { scenario: 'lost-write' });
  const r = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', item: 'ID', value: 7, dryRun: false, confirmed: true },
  });
  assert.equal(r.structuredContent.outcome, 'uncertain');
  assert.equal(r.structuredContent.sessionTarget.status, 'reconciliation-required');
  const next = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', item: 'LED', value: 1, dryRun: false, confirmed: true },
  });
  assert.equal(next.isError, true);
  assert.match(next.content[0].text, /reconciliation/);
});
test('occupied destination is not retargeted', async (t) => {
  const c = await client(t, true, { scenario: 'occupied' });
  const r = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', item: 'ID', value: 7, dryRun: false, confirmed: true },
  });
  assert.equal(r.structuredContent.outcome, 'not_written');
  assert.equal(r.structuredContent.location.id, 1);
  assert.equal(r.structuredContent.sessionTarget.id, 1);
  assert.equal(r.structuredContent.sessionTarget.status, 'ready');
});
test('generic table stdio: explicit torque item writes use preview/confirmation and registered source metadata', async (t) => {
  const c = await client(t, true);
  const table = await c.callTool({
    name: 'dynamixel_table',
    arguments: { catalogId: 'x_series/xl_series/xl330-m288', query: 'Torque Enable' },
  });
  assert.equal(table.structuredContent.items[0].write.status, 'resolved');
  const preview = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', item: 'Torque Enable', value: 1 },
  });
  assert.equal(preview.structuredContent.executed, false);
  const denied = await c.callTool({
    name: 'dynamixel_write',
    arguments: { target: 'synthetic', item: 'Torque Enable', value: 1, dryRun: false },
  });
  assert.equal(denied.isError, true);
  assert.match(denied.content[0].text, /confirmation/);
  const actual = await c.callTool({
    name: 'dynamixel_write',
    arguments: {
      target: 'synthetic',
      item: 'Torque Enable',
      value: 1,
      dryRun: false,
      confirmed: true,
    },
  });
  assert.equal(actual.structuredContent.outcome, 'verified');
  const read = await c.callTool({
    name: 'dynamixel_read',
    arguments: { target: 'synthetic', item: 'Torque Enable', dryRun: false, confirmed: true },
  });
  assert.equal(read.isError, undefined);
  assert.equal(read.structuredContent.items[0].value, 1);
});
