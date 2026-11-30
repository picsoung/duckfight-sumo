import { ArenaView } from './viewer.js';
import { BoutSound } from './sound.js';
import { CAMERA_PRESETS } from './camera.js';
import { outcomeNotice, replaySeekTime } from './outcome.js';

const $ = (id) => document.getElementById(id);
const inventory = new Map();
const uploads = new Set();
const sound = new BoutSound();
const rungBells = new Set();
let nativeBroadcast = false,
  controlsTimeout;
let viewer, currentId, currentMatch, sceneFingerprint;
let selectedRound = -1,
  replayGeneration = 0,
  running = false,
  ready = false;
let liveSource,
  followingLive = false,
  liveRound = -1,
  lastLive;
let streamVersion = 0,
  pendingLive,
  consumingLive = false;
let exhibitionPreset,
  tacticNames = {};

function tacticLabel(strategy, contract) {
  return contract === 'sumo_v1'
    ? 'Autonomous policy'
    : (tacticNames[strategy] || strategy || 'Hold position').split(' · ')[0];
}

function facts(radius, limit) {
  $('ring-size').textContent = `Ø ${Number((radius * 2).toFixed(2))} m`;
  $('bout-limit').textContent = `${limit} sec`;
}

function syncPolicy(side) {
  const policy = inventory.get($(`policy-${side}`).value);
  const autonomous = policy?.contract === 'sumo_v1';
  const label = tacticLabel(policy?.strategy, policy?.contract);
  $(`contract-${side}`).textContent =
    policy?.error || policy?.match_error ||
    (autonomous
      ? 'Autonomous team policy'
      : policy?.id === 'hold'
        ? 'Joint-target baseline · untrained'
        : policy?.practice ? `Practice walker · ${label}` : `Tactic from file · ${label}`);
  if (!currentMatch) {
    $(`name-${side}`).textContent =
      policy?.name.replace(' · built-in', '') || 'Choose a policy';
    $(`tactic-${side}`).textContent = policy?.match_error || policy?.error ? '' : label;
  }
}

async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(
      typeof error.detail === 'string'
        ? error.detail
        : `Request failed (${response.status}).`,
    );
  }
  return response.json();
}

function message(title, description, error = false) {
  $('result-heading').textContent = title;
  $('result-description').textContent = description;
  $('result-description').classList.toggle('error', error);
}

function clockText(seconds) {
  const remaining = Math.max(0, Math.ceil(seconds - 1e-6));
  return `${Math.floor(remaining / 60)
    .toString()
    .padStart(2, '0')}:${(remaining % 60).toString().padStart(2, '0')}`;
}

function showCue(value, caption) {
  if ($('countdown-value').textContent !== value)
    $('countdown-value').textContent = value;
  if ($('countdown-caption').textContent !== caption)
    $('countdown-caption').textContent = caption;
  $('start-overlay').hidden = false;
}

function showOutcome(summary, round = null) {
  $('start-overlay').hidden = true;
  const notice = outcomeNotice(summary, round);
  $('bout-result-title').textContent = notice.title;
  $('bout-result-detail').textContent = notice.detail;
  $('bout-result').hidden = false;
}

function revealBroadcastControls() {
  if (!document.body.classList.contains('broadcast-mode')) return;
  document.body.classList.add('show-broadcast-controls');
  clearTimeout(controlsTimeout);
  controlsTimeout = setTimeout(
    () => document.body.classList.remove('show-broadcast-controls'),
    2500,
  );
}

async function enterBroadcast() {
  sound.arm();
  document.body.classList.add('broadcast-mode');
  revealBroadcastControls();
  try {
    await document.querySelector('.stage').requestFullscreen();
    nativeBroadcast = true;
    $('broadcast-exit').textContent = 'Exit fullscreen';
  } catch {
    // The same ring-only layout works when embedded browsers deny native fullscreen.
    nativeBroadcast = false;
  }
}

async function exitBroadcast() {
  document.body.classList.remove('broadcast-mode', 'show-broadcast-controls');
  if (document.fullscreenElement)
    await document.exitFullscreen().catch(() => {});
  nativeBroadcast = false;
  $('broadcast-exit').textContent = 'Exit broadcast';
}

function syncMode() {
  const single = $('match-mode').value === 'single';
  $('mode-note').textContent = single
    ? 'One bout, then stop. Start the next bout when you are ready.'
    : 'First to two wins, with up to five rounds including draws.';
  updateControls();
}

function reason(round) {
  const who =
    round.winner === null ? 'Draw' : `Corner ${'AB'[round.winner]} wins`;
  const descriptions = {
    ringout: 'ring-out',
    timeout: 'time limit',
    double_ringout: 'double ring-out',
    policy_fault: 'policy fault',
    simulation_fault: 'simulation fault',
  };
  return `${who} · ${descriptions[round.reason] || round.reason}`;
}

function updateControls() {
  $('match-form')
    .querySelectorAll('button, input, select')
    .forEach((element) => {
      const side = /^(?:upload|file)-([ab])$/.exec(element.id)?.[1];
      element.disabled = side ? uploads.has(side) : running;
    });
  const busy = running || uploads.size > 0 || !ready;
  const ineligible = ['a', 'b'].some((side) => {
    const policy = inventory.get($(`policy-${side}`).value);
    return !policy || policy.error || policy.match_error;
  });
  $('run').disabled = busy || ineligible;
  const single = $('match-mode').value === 'single';
  const label = running
    ? single
      ? 'Bout running…'
      : 'Match running…'
    : single
      ? 'Start bout'
      : 'Start match';
  $('run').firstChild.textContent = `${label} `;
  $('broadcast-run').textContent = label;
  $('broadcast-run').disabled = $('run').disabled;
  $('exhibition').disabled = busy || !exhibitionPreset?.available;
  for (const side of ['a', 'b']) syncPolicy(side);
}

function setBusy(busy) {
  running = busy;
  updateControls();
}

function populatePolicies(selectSide, policyId) {
  const items = [...inventory.values()].sort((a, b) =>
    a.id === 'hold' ? -1 : b.id === 'hold' ? 1 : a.name.localeCompare(b.name),
  );
  for (const side of ['a', 'b']) {
    const select = $(`policy-${side}`);
    const previous = select.value;
    select.replaceChildren();
    for (const policy of items) {
      const option = document.createElement('option');
      option.value = policy.id;
      option.textContent = policy.name;
      option.disabled = Boolean(policy.error);
      select.append(option);
    }
    if (inventory.has(previous)) select.value = previous;
    if (selectSide === side && !running) select.value = policyId;
  }
}

async function uploadPolicy(side, file) {
  if (!file) return;
  const status = $(`upload-status-${side}`);
  status.hidden = false;
  status.classList.remove('error');
  if (
    !file.name.toLowerCase().endsWith('.onnx') ||
    file.size > 32 * 1024 * 1024
  ) {
    status.textContent = 'Choose an ONNX file up to 32 MiB.';
    status.classList.add('error');
    return;
  }
  uploads.add(side);
  updateControls();
  status.textContent = `Validating ${file.name}…`;
  try {
    const policy = await api(
      `/api/policies?filename=${encodeURIComponent(file.name)}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: file,
      },
    );
    inventory.set(policy.id, policy);
    populatePolicies(side, policy.id);
    status.textContent = policy.match_error || (running
      ? `${file.name} uploaded. Available for the next match.`
      : `${file.name} ready · ${policy.contract}`);
    status.classList.toggle('error', Boolean(policy.match_error));
    if (!currentMatch) $(`name-${side}`).textContent = policy.name;
  } catch (error) {
    status.textContent = error.message;
    status.classList.add('error');
  } finally {
    uploads.delete(side);
    updateControls();
    $(`file-${side}`).value = '';
  }
}

function closeLive() {
  streamVersion++;
  liveSource?.close();
  liveSource = null;
  pendingLive = null;
  followingLive = false;
  liveRound = -1;
  $('live-badge').hidden = true;
  $('go-live').hidden = true;
  $('start-overlay').hidden = true;
}

async function ensureScene(identity, fingerprint, valid) {
  if (fingerprint === sceneFingerprint) return true;
  const descriptor = await api(`/api/matches/${identity}/scene`);
  if (!valid()) return false;
  viewer.loadScene(descriptor);
  sceneFingerprint = fingerprint;
  return true;
}

async function consumeLive() {
  if (consumingLive) return;
  consumingLive = true;
  try {
    while (pendingLive) {
      const { identity, version, state } = pendingLive;
      pendingLive = null;
      if (identity !== currentId || version !== streamVersion) continue;
      lastLive = state;
      if (state.kind === 'error') {
        showError(new Error(state.error));
        continue;
      }
      if (!followingLive || !state.poses) continue;
      const valid = () =>
        identity === currentId && version === streamVersion && followingLive;
      if (!(await ensureScene(identity, state.model_sha256, valid)) || !valid())
        continue;
      if (liveRound !== state.round) {
        liveRound = state.round;
        selectedRound = -1;
        viewer.startLive(state.time_limit);
        viewer.setRadius(state.radius);
        viewer.setSides(state.entrants_by_side);
        $('play').disabled = true;
        $('timeline').disabled = true;
        $('speed').disabled = true;
        if (currentMatch) renderRounds();
      }
      const final = ['round_end', 'match_end'].includes(state.kind);
      viewer.pushLive(state.elapsed, state.poses, final);
      if (state.kind === 'countdown') {
        $('bout-result').hidden = true;
        showCue(String(state.countdown), 'GET READY');
      } else if (
        ['frame', 'round_start'].includes(state.kind) &&
        state.elapsed < 0.8
      ) {
        $('bout-result').hidden = true;
        showCue('FIGHT', '');
        const bellId = `${identity}:${state.round}`;
        if (!rungBells.has(bellId)) {
          rungBells.add(bellId);
          sound.bell();
        }
      } else {
        $('start-overlay').hidden = true;
      }
      if (state.kind === 'round_end') {
        showOutcome({
          rules: { max_rounds: currentMatch?.rules.max_rounds || 1, time_limit: state.time_limit },
          policies: state.policies, score: state.score,
        }, { ...state, number: state.round });
      }
      $('live-badge').hidden = false;
      $('live-badge').textContent =
        state.kind === 'countdown'
          ? 'READY'
          : state.realtime_factor < 0.95
            ? `LIVE ${state.realtime_factor.toFixed(2)}×`
            : 'LIVE';
      $('arena-state').textContent =
        state.kind === 'countdown'
          ? `Starts in ${state.countdown}…`
          : final
            ? `Round ${state.round} · ${reason(state)}`
            : `Round ${state.round} · Live match`;
      $('score-a').textContent = state.score[0];
      $('score-b').textContent = state.score[1];
      $('name-a').textContent = state.policies[0].name;
      $('name-b').textContent = state.policies[1].name;
      for (const [i, side] of ['a', 'b'].entries())
        $(`tactic-${side}`).textContent = tacticLabel(
          state.policies[i].strategy,
          state.policies[i].contract,
        );
      $('contact-stat').textContent =
        `Contact ${(state.metrics?.contact_seconds || 0).toFixed(1)} s`;
    }
  } catch (error) {
    showError(error);
  } finally {
    consumingLive = false;
  }
}

function connectLive(identity) {
  closeLive();
  followingLive = true;
  lastLive = null;
  const version = streamVersion;
  const source = new EventSource(`/api/matches/${identity}/events`);
  liveSource = source;
  $('go-live').hidden = false;
  $('go-live').disabled = true;
  $('arena-state').textContent = 'Connecting to the live match…';
  source.onmessage = (event) => {
    if (identity !== currentId || version !== streamVersion) return;
    const state = JSON.parse(event.data);
    pendingLive = { identity, version, state };
    void consumeLive();
    if (['match_end', 'error'].includes(state.kind)) {
      source.close();
    }
  };
  source.onerror = () => {
    if (
      followingLive &&
      identity === currentId &&
      source.readyState !== EventSource.CLOSED
    ) {
      $('arena-state').textContent = 'Reconnecting to the live match…';
    }
  };
}

async function showRound(index, { atEnd = false } = {}) {
  if (!currentMatch || index < 0 || index >= currentMatch.rounds.length) return;
  // Reserve the selection before fetching, so progress polling cannot replace it.
  selectedRound = index;
  followingLive = false;
  $('start-overlay').hidden = true;
  if (!atEnd) $('bout-result').hidden = true;
  $('live-badge').hidden = true;
  $('go-live').disabled = false;
  const identity = currentId,
    generation = ++replayGeneration;
  const round = currentMatch.rounds[index];
  $('arena-state').textContent = `Loading round ${index + 1}…`;
  viewer.playing = false;
  $('play').textContent = 'Play replay';
  const valid = () =>
    identity === currentId && generation === replayGeneration && !followingLive;
  const data = await api(`/api/matches/${identity}/rounds/${index + 1}`);
  if (
    !valid() ||
    !(await ensureScene(identity, currentMatch.model_sha256, valid)) ||
    !valid()
  )
    return;
  viewer.setSides(round.entrants_by_side);
  viewer.setRadius(currentMatch.rules.radius);
  viewer.setReplay(data);
  facts(currentMatch.rules.radius, currentMatch.rules.time_limit);
  $('contact-stat').textContent = round.metrics
    ? `Contact total ${Number(round.metrics.contact_seconds || 0).toFixed(1)} s`
    : 'Recorded bout';
  if (atEnd) viewer.seek(viewer.duration);
  if (atEnd) showOutcome(currentMatch, round);
  selectedRound = index;
  $('play').disabled = data.time.length < 2;
  $('timeline').disabled = data.time.length < 2;
  $('speed').disabled = false;
  $('arena-state').textContent = `Round ${index + 1} replay · ${reason(round)}`;
  renderRounds();
}

function renderRounds() {
  $('rounds').replaceChildren();
  currentMatch.rounds.forEach((round, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.classList.toggle('active', index === selectedRound);
    button.setAttribute('aria-pressed', String(index === selectedRound));
    const strong = document.createElement('strong');
    strong.textContent = `Round ${round.number} · ${round.elapsed.toFixed(2)} s`;
    button.append(strong, document.createTextNode(reason(round)));
    button.addEventListener('click', () => showRound(index).catch(showError));
    $('rounds').append(button);
  });
}

function renderResult(summary, progress) {
  const single = summary.rules.max_rounds === 1;
  $('name-a').textContent = summary.policies[0].name;
  $('name-b').textContent = summary.policies[1].name;
  $('score-a').textContent = summary.score[0];
  $('score-b').textContent = summary.score[1];
  for (const [i, side] of ['a', 'b'].entries())
    $(`tactic-${side}`).textContent = tacticLabel(
      summary.policies[i].strategy,
      summary.policies[i].contract,
    );
  renderRounds();
  if (progress.status === 'running') {
    message(
      lastLive?.kind === 'countdown'
        ? `Starts in ${lastLive.countdown}…`
        : single
          ? 'The bout is in the ring.'
          : `Round ${progress.round || 1} is in the ring.`,
      summary.realtime
        ? 'Watch the match live. Select a completed round to replay it, then use Watch live to return.'
        : 'The server is computing this match. Completed rounds are ready to replay.',
    );
  } else if (summary.status === 'finished') {
    message(
      `Corner ${'AB'[summary.winner]} takes the ${single ? 'bout' : 'match'}.`,
      `${summary.policies[summary.winner].name} wins ${summary.score.join(' : ')}. ${summary.rounds.at(-1)?.metrics ? `${Number(summary.rounds.at(-1).metrics.contact_seconds || 0).toFixed(1)} s of robot contact. ` : ''}Replay a round to inspect the finish.`,
    );
  } else if (summary.status === 'draw') {
    const notice = outcomeNotice(summary);
    message(
      notice.title,
      notice.detail,
    );
  } else if (summary.status === 'void') {
    message(
      'Simulator fault. Match void.',
      'No winner was awarded. The recorded rounds and fault details are saved for inspection.',
      true,
    );
  }
}

function showError(error) {
  $('start-overlay').hidden = true;
  message(
    'The match could not finish.',
    `${error.message} Check the local runner log, then try again.`,
    true,
  );
}

async function watch(identity) {
  while (currentId === identity) {
    const result = await api(`/api/matches/${identity}`);
    if (currentId !== identity) return;
    const active = ['running', 'queued'].includes(result.progress.status);
    if (result.match) {
      currentMatch = result.match;
      if (active && currentMatch.realtime && !liveSource) {
        setBusy(true);
        connectLive(identity);
      }
      renderResult(currentMatch, result.progress);
      if (!active) {
        const atEnd = followingLive || selectedRound < 0;
        const showResult = atEnd || selectedRound < 0;
        closeLive();
        if (currentMatch.rounds.length && (atEnd || selectedRound < 0)) {
          await showRound(currentMatch.rounds.length - 1, { atEnd });
        }
        if (showResult && currentMatch.status !== 'failed')
          showOutcome(currentMatch);
      } else if (
        !followingLive &&
        selectedRound < 0 &&
        currentMatch.rounds.length
      ) {
        await showRound(currentMatch.rounds.length - 1);
      }
    }
    if (result.progress.status === 'failed')
      throw new Error(result.progress.error || 'Runner failed.');
    if (!active) break;
    await new Promise((resolve) => setTimeout(resolve, 700));
  }
  await history();
}

async function history() {
  const rows = await api('/api/matches');
  $('history').replaceChildren();
  if (!rows.length) {
    const p = document.createElement('p');
    p.textContent = 'No recorded matches yet.';
    $('history').append(p);
  }
  for (const row of rows) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = `${row.policies[0].name} vs ${row.policies[1].name}`;
    const score = document.createElement('span');
    score.textContent = `${row.score.join(' : ')} · ${row.status}`;
    button.append(score);
    button.addEventListener('click', async () => {
      if (running) return;
      closeLive();
      currentId = row.id;
      window.history.replaceState(null, '', `#match=${row.id}`);
      currentMatch = null;
      selectedRound = -1;
      try {
        await watch(row.id);
      } catch (error) {
        showError(error);
      } finally {
        closeLive();
        setBusy(false);
      }
    });
    $('history').append(button);
  }
}

$('match-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!viewer || $('run').disabled) return;
  sound.arm();
  const request = Object.fromEntries(
    new FormData(event.currentTarget).entries(),
  );
  for (const key of ['radius', 'time_limit', 'seed'])
    request[key] = Number(request[key]);
  request.realtime = true;
  request.countdown_seconds = 3;
  facts(request.radius, request.time_limit);
  $('contact-stat').textContent = 'Contact 0.0 s';
  $('stage-clock').textContent = clockText(request.time_limit);
  closeLive();
  viewer.playing = false;
  currentMatch = null;
  selectedRound = -1;
  $('bout-result').hidden = true;
  showCue('', 'PREPARING');
  $('rounds').replaceChildren();
  $('score-a').textContent = $('score-b').textContent = '0';
  for (const side of ['a', 'b'])
    $(`name-${side}`).textContent = $(
      `policy-${side}`,
    ).selectedOptions[0].textContent.replace(' · built-in', '');
  setBusy(true);
  message(
    'Preparing the matchup.',
    'Loading the frozen policies and assembling the live arena.',
  );
  try {
    const result = await api('/api/matches', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
    });
    currentId = result.id;
    window.history.replaceState(null, '', `#match=${result.id}`);
    await watch(result.id);
  } catch (error) {
    showError(error);
  } finally {
    closeLive();
    setBusy(false);
  }
});

for (const side of ['a', 'b']) {
  $(`upload-${side}`).addEventListener('click', () =>
    $(`file-${side}`).click(),
  );
  $(`file-${side}`).addEventListener('change', (event) =>
    uploadPolicy(side, event.target.files[0]),
  );
  $(`policy-${side}`).addEventListener('change', () => {
    $(`upload-status-${side}`).hidden = true;
    updateControls();
  });
}
$('go-live').addEventListener('click', () => {
  if (!lastLive || !running) return;
  replayGeneration++;
  followingLive = true;
  liveRound = -1;
  $('go-live').disabled = true;
  pendingLive = {
    identity: currentId,
    version: streamVersion,
    state: lastLive,
  };
  void consumeLive();
});
$('play').addEventListener('click', () => {
  if (!viewer?.replay) return;
  $('bout-result').hidden = true;
  if (viewer.elapsed >= viewer.duration) viewer.seek(0);
  viewer.playing = !viewer.playing;
  $('play').textContent = viewer.playing ? 'Pause replay' : 'Play replay';
});
$('timeline').addEventListener('input', (event) => {
  viewer.playing = false;
  $('play').textContent = 'Play replay';
  viewer.seek(replaySeekTime(Number(event.target.value), viewer.duration));
  const round = currentMatch?.rounds[selectedRound];
  if (round && viewer.elapsed >= viewer.duration) showOutcome(currentMatch, round);
  else $('bout-result').hidden = true;
});
$('speed').addEventListener('change', (event) => {
  viewer.rate = Number(event.target.value);
});

async function init() {
  try {
    await Promise.all([
      document.fonts.load('400 64px Anton'),
      document.fonts.load('700 64px "DM Sans"'),
    ]);
    viewer = new ArenaView(
      $('viewport'),
      (elapsed, duration) => {
        $('timeline').max = Number((duration || 1).toFixed(3));
        $('timeline').value = elapsed;
        $('clock').textContent = `${elapsed.toFixed(2)} s`;
        const completedRound = !followingLive && duration > 0 && elapsed >= duration
          ? currentMatch?.rounds[selectedRound] : null;
        $('stage-clock').textContent = clockText(
          completedRound?.reason === 'timeout' ? 0 : (currentMatch?.rules.time_limit ||
            lastLive?.time_limit ||
            Number($('limit').value)) - elapsed,
        );
      },
      () => {
        $('play').textContent = 'Play replay';
        const round = currentMatch?.rounds[selectedRound];
        if (round) showOutcome(currentMatch, round);
      },
    );
    const cameraControls = document.querySelectorAll('[data-camera]');
    for (const control of cameraControls) {
      for (const [id, label] of [...CAMERA_PRESETS, ['manual', 'Manual']]) {
        const option = new Option(label, id);
        option.disabled = id === 'manual';
        control.add(option);
      }
      control.addEventListener('change', () => viewer.setCamera(control.value));
    }
    viewer.onCameraChange = (mode) => {
      cameraControls.forEach((control) => { control.value = mode; });
    };
    const [policies, preview, presets] = await Promise.all([
      api('/api/policies'),
      api('/api/preview'),
      api('/api/presets'),
    ]);
    exhibitionPreset = presets.exhibition;
    tacticNames = presets.tactics;
    policies.forEach((policy) => inventory.set(policy.id, policy));
    populatePolicies();
    if (policies.length > 1) $('policy-a').value = policies[1].id;
    if (exhibitionPreset.available) {
      $('policy-a').value = exhibitionPreset.request.a;
      $('policy-b').value = exhibitionPreset.request.b;
    } else {
      $('exhibition-note').textContent =
        'Upload two policies to make a matchup. The exhibition needs the official walking baselines.';
    }
    for (const side of ['a', 'b'])
      $(`name-${side}`).textContent = $(
        `policy-${side}`,
      ).selectedOptions[0].textContent.replace(' · built-in', '');
    viewer.loadScene(preview.scene, preview.pose);
    sceneFingerprint = preview.model_sha256;
    viewer.setRadius(preview.radius);
    await viewer.ready;
    $('scene-loading').hidden = true;
    ready = true;
    updateControls();
    syncMode();
    await history();
    const linked = /^#match=([a-f0-9]{16})$/.exec(window.location.hash);
    if (linked) {
      currentId = linked[1];
      try {
        await watch(currentId);
      } finally {
        setBusy(false);
      }
    }
  } catch (error) {
    $('scene-loading').textContent =
      'The arena could not load. Check the local server, then reload.';
    showError(error);
  }
}

document.querySelectorAll('[data-sound-toggle]').forEach((button) =>
  button.addEventListener('click', () => {
    const enabled = sound.toggle();
    document.querySelectorAll('[data-sound-toggle]').forEach((control) => {
      control.textContent = enabled ? 'Sound on' : 'Sound off';
      control.setAttribute('aria-pressed', String(enabled));
    });
  }),
);
$('broadcast-toggle').addEventListener('click', enterBroadcast);
$('broadcast-exit').addEventListener('click', exitBroadcast);
$('broadcast-run').addEventListener('click', () =>
  $('match-form').requestSubmit(),
);
$('match-mode').addEventListener('change', syncMode);
$('limit').addEventListener('change', () => {
  if (!running && !currentMatch) {
    $('stage-clock').textContent = clockText(Number($('limit').value));
    facts(Number($('radius').value), Number($('limit').value));
  }
});
$('radius').addEventListener('change', () => {
  if (!running && !currentMatch)
    facts(Number($('radius').value), Number($('limit').value));
});
$('exhibition').addEventListener('click', () => {
  if (running || !exhibitionPreset?.available || !ready) return;
  const mapping = {
    a: 'policy-a',
    b: 'policy-b',
    radius: 'radius',
    time_limit: 'limit',
    seed: 'seed',
    mode: 'match-mode',
  };
  for (const [key, id] of Object.entries(mapping))
    $(id).value = exhibitionPreset.request[key];
  syncMode();
  $('match-form').requestSubmit();
});
document.addEventListener('mousemove', revealBroadcastControls);
document.addEventListener('fullscreenchange', () => {
  if (nativeBroadcast && !document.fullscreenElement) void exitBroadcast();
});
document.addEventListener('keydown', (event) => {
  if (!document.body.classList.contains('broadcast-mode')) return;
  revealBroadcastControls();
  if (event.key === 'Escape' && !document.fullscreenElement)
    void exitBroadcast();
  if (
    event.code === 'Space' &&
    !['BUTTON', 'INPUT', 'SELECT', 'TEXTAREA'].includes(event.target.tagName)
  ) {
    event.preventDefault();
    if (!$('broadcast-run').disabled) $('match-form').requestSubmit();
  }
});

init();
