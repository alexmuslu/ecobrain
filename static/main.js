const TARGET_TEMP = 18;
const SCALE_MIN = -10;
const SCALE_MAX = 30;

const $ = (id) => document.getElementById(id);
const INTERRUPTED_MESSAGE = 'Progress interrupted. Refresh the page and try again.';
let simulationRunning = false;

const LOCATION_MESSAGES = {
    'not shared': 'Ecobrain needs your location for the outdoor weather. Allow location access for this page, then run the simulation again.',
    'blocked in browser settings': 'Location is blocked for this page. Click the icon to the left of the address bar, allow Location, then run the simulation again.',
    'not available on this device': 'This device could not find its location. Turn on location services in your system settings, then run the simulation again.',
    'not supported by this browser': 'This browser cannot share your location. Open the page in a recent Chrome, Edge or Firefox.',
};

function showInterrupted() {
    $('errorBox').textContent = INTERRUPTED_MESSAGE;
    $('errorBox').classList.remove('hidden');
    $('progressinfo').textContent = 'Progress interrupted.';
}

// ---------------------------------------------------------------- version picker
const VERSION_KEY = 'ecobrainVersion';
let currentVersion = null;

function versionOptions() {
    return Array.from(document.querySelectorAll('.version-option'));
}

function selectVersion(version, { remember = true } = {}) {
    const option = versionOptions().find((o) => o.dataset.version === version && !o.disabled);
    if (!option) return;
    currentVersion = version;
    $('versionLabel').textContent = version;
    versionOptions().forEach((o) => o.setAttribute('aria-checked', String(o === option)));
    if (!simulationRunning) $('progressinfo').textContent = option.dataset.hint;
    $('dataBoxes').classList.add('hidden');      // a result belongs to the version that made it
    $('errorBox').classList.add('hidden');
    $('progressBarWrap').classList.add('hidden');
    if (remember) {
        try { localStorage.setItem(VERSION_KEY, version); } catch (e) { /* storage unavailable */ }
    }
}

function setMenuOpen(open) {
    $('versionMenu').classList.toggle('hidden', !open);
    $('versionButton').setAttribute('aria-expanded', String(open));
    if (open) {
        const checked = versionOptions().find((o) => o.getAttribute('aria-checked') === 'true');
        (checked || versionOptions().find((o) => !o.disabled)).focus();
    }
}

function setupVersionPicker() {
    let saved = null;
    try { saved = localStorage.getItem(VERSION_KEY); } catch (e) { /* storage unavailable */ }
    const fallback = $('versionPicker').dataset.default;
    selectVersion(saved || fallback, { remember: false });
    if (!currentVersion) selectVersion(fallback, { remember: false });

    $('versionButton').addEventListener('click', () => {
        setMenuOpen($('versionMenu').classList.contains('hidden'));
    });
    versionOptions().forEach((option) => {
        option.addEventListener('click', () => {
            selectVersion(option.dataset.version);
            setMenuOpen(false);
            $('versionButton').focus();
        });
    });
    $('versionMenu').addEventListener('keydown', (event) => {
        const enabled = versionOptions().filter((o) => !o.disabled);
        const index = enabled.indexOf(document.activeElement);
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault();
            const step = event.key === 'ArrowDown' ? 1 : -1;
            enabled[(index + step + enabled.length) % enabled.length].focus();
        }
    });
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && !$('versionMenu').classList.contains('hidden')) {
            setMenuOpen(false);
            $('versionButton').focus();
        }
    });
    document.addEventListener('click', (event) => {
        if (!$('versionPicker').contains(event.target)) setMenuOpen(false);
    });
}

document.addEventListener('DOMContentLoaded', () => {
    $('addDataBtn').addEventListener('click', runSimulation);
    setupVersionPicker();

    // Live progress over Socket.IO (skipped if the library failed to load)
    if (typeof io !== 'undefined') {
        const socket = io();
        socket.on('progress_update', (data) => {
            const percent = Math.min(100, Math.max(0, data.percent ?? 0));
            $('progressinfo').textContent = `${data.progress} – ${percent}%`;
            $('progressBarWrap').classList.remove('hidden');
            $('progressBarWrap').setAttribute('aria-valuenow', percent);
            $('progressBar').style.width = `${percent}%`;
        });
        // Server stopped while a simulation was running
        socket.on('disconnect', () => {
            if (simulationRunning) showInterrupted();
        });
    }

    updateScale(
        parseFloat($('indoorTemperature').dataset.temp),
        parseFloat($('outdoorTemperature').dataset.temp)
    );

    try {
        const place = localStorage.getItem('ecobrainLocation');
        if (place) showPlace(place);
    } catch (e) { /* storage unavailable */ }
});

function showPlace(place) {
    $('tagline').textContent = `Heating planner for a 50 m² home in ${place}`;
}

// Ask the browser for the user's position.
// Resolves { coords, reason }: coords is null when the position is not available.
async function getLocation() {
    if (!('geolocation' in navigator)) return { coords: null, reason: 'not supported by this browser' };

    let state = 'prompt';
    try {
        state = (await navigator.permissions.query({ name: 'geolocation' })).state;
    } catch (e) { /* Permissions API unavailable: let the browser ask */ }
    if (state === 'denied') return { coords: null, reason: 'blocked in browser settings' };
    if (state === 'prompt') $('progressinfo').textContent = 'Waiting for your location permission – 0%';

    // Some browsers report an error first and the real position a moment later,
    // so keep listening until a position arrives instead of stopping at the first error.
    return new Promise((resolve) => {
        let lastError = null;
        let finished = false;
        const finish = (result) => {
            if (finished) return;
            finished = true;
            clearTimeout(timer);
            navigator.geolocation.clearWatch(watchId);
            resolve(result);
        };

        const watchId = navigator.geolocation.watchPosition(
            (pos) => finish({ coords: { lat: pos.coords.latitude, lon: pos.coords.longitude }, reason: null }),
            async (err) => {
                lastError = err;
                console.warn(`Location error (still waiting): code ${err.code}, ${err.message}`);
                if (err.code === err.PERMISSION_DENIED) {
                    // Stop only if the permission is really denied, not for a passing error
                    try {
                        const now = (await navigator.permissions.query({ name: 'geolocation' })).state;
                        if (now === 'denied') finish({ coords: null, reason: 'not shared' });
                    } catch (e) { finish({ coords: null, reason: 'not shared' }); }
                }
            },
            { maximumAge: 10 * 60 * 1000 }
        );

        // Give up after a while; allow more time when the user still has to answer the permission prompt
        const timer = setTimeout(() => finish({
            coords: null,
            reason: lastError && lastError.code === lastError.PERMISSION_DENIED ? 'not shared' : 'not available on this device',
        }), state === 'prompt' ? 120000 : 20000);
    });
}

function toPercent(temp) {
    const clamped = Math.min(SCALE_MAX, Math.max(SCALE_MIN, temp));
    return ((clamped - SCALE_MIN) / (SCALE_MAX - SCALE_MIN)) * 100;
}

function updateScale(indoor, outdoor) {
    $('markerTarget').style.left = `${toPercent(TARGET_TEMP)}%`;

    if (!Number.isNaN(outdoor)) {
        $('markerOutdoor').style.left = `${toPercent(outdoor)}%`;
    } else {
        $('markerOutdoor').classList.add('hidden');
    }

    if (Number.isNaN(indoor)) {
        $('markerIndoor').classList.add('hidden');
        $('gapNote').textContent = 'No indoor reading yet. Run a simulation to take one.';
        return;
    }

    $('markerIndoor').classList.remove('hidden');
    $('markerIndoor').style.left = `${toPercent(indoor)}%`;

    const gap = TARGET_TEMP - indoor;
    const gapEl = $('scaleGap');
    if (gap > 0) {
        gapEl.style.left = `${toPercent(indoor)}%`;
        gapEl.style.width = `${toPercent(TARGET_TEMP) - toPercent(indoor)}%`;
        $('gapNote').textContent = `The room needs ${gap.toFixed(1)} °C more to reach the target.`;
    } else {
        gapEl.style.width = '0';
        $('gapNote').textContent = 'The room is already at or above the target. No heating needed.';
    }
}

function showReadings(indoor, outdoor) {
    if (indoor && !indoor.error) {
        const t = parseFloat(indoor.temperature);
        $('indoorTemperature').textContent = t.toFixed(1);
        $('indoorHumidity').textContent = indoor.humidity;
        $('indoorDate').textContent = indoor.date;
        $('indoorTemperature').dataset.temp = t;
    }
    if (outdoor && !outdoor.error) {
        const t = parseFloat(outdoor.temperature);
        $('outdoorTemperature').textContent = t.toFixed(1);
        $('outdoorHumidity').textContent = outdoor.humidity;
        $('outdoorTemperature').dataset.temp = t;
    }
    updateScale(
        parseFloat($('indoorTemperature').dataset.temp),
        parseFloat($('outdoorTemperature').dataset.temp)
    );
}

function randomIndoorReading() {
    return {
        temperature: (Math.floor(Math.random() * 1100) + 500) / 100, // 5.00 – 15.99 °C
        humidity: Math.floor(Math.random() * 31) + 40,               // 40 – 70 %
        date: new Date().toLocaleString('en-GB', { hour12: false }).replace(/\/|, /g, '-'),
    };
}

async function postJson(url, body) {
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
    });
    if (!response.ok) {
        let message = `${url} failed with status ${response.status}. Check the server terminal for details.`;
        try { message = (await response.json()).message || message; } catch (e) { /* not JSON */ }
        throw new Error(message);
    }
    return response.json();
}

async function runSimulation() {
    const button = $('addDataBtn');
    simulationRunning = true;
    button.disabled = true;
    $('versionButton').disabled = true;
    setMenuOpen(false);
    button.textContent = 'Running simulation…';
    $('errorBox').classList.add('hidden');
    $('progressBar').style.width = '0%';
    $('progressBarWrap').classList.remove('hidden');
    $('progressinfo').textContent = 'Finding your location – 0%';

    try {
        // 1. Save a new indoor reading (and fetch outdoor weather) first,
        // 2. show it, 3. only then start the demo so it uses the new data.
        const { coords, reason } = await getLocation();
        if (!coords) throw new Error(LOCATION_MESSAGES[reason] || LOCATION_MESSAGES['not available on this device']);
        $('progressinfo').textContent = 'Taking a new indoor reading – 0%';
        const update = await postJson('/update-data', { ...randomIndoorReading(), ...coords });
        if (update.location) {
            showPlace(update.location);
            try { localStorage.setItem('ecobrainLocation', update.location); } catch (e) { /* storage unavailable */ }
        }
        const recentResponse = await fetch('/fetch-recent-data');
        if (!recentResponse.ok) throw new Error(INTERRUPTED_MESSAGE);
        const recent = await recentResponse.json();
        showReadings(recent.indoor_info, recent.outdoor_info);

        const data = await postJson('/start-heating-demo', { version: currentVersion });
        if (data.status !== 'success') {
            throw new Error(data.message || 'The simulation did not finish.');
        }
        showResult(data);
    } catch (error) {
        // TypeError = server unreachable ("Failed to fetch"), SyntaxError = HTML instead of JSON
        if (error instanceof TypeError || error instanceof SyntaxError) {
            showInterrupted();
        } else {
            $('errorBox').textContent = error.message;
            $('errorBox').classList.remove('hidden');
            $('progressinfo').textContent = 'Simulation stopped.';
        }
    } finally {
        simulationRunning = false;
        button.disabled = false;
        $('versionButton').disabled = false;
        button.textContent = 'Run heating simulation';
    }
}

function formatMinutes(minutes) {
    if (minutes < 60) return `${minutes}m`;
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    return rest ? `${hours}h${rest}m` : `${hours}h`;
}

// Physics check: time to 18 °C under the kW unit, the scientific estimate and an accuracy ring
function showPhysics(physics, recommendedKw) {
    const box = $('physicsBox');
    const line = $('agreement');
    const note = $('agreementNote');
    const accuracy = $('accuracyBox');
    const time = $('resultTime');
    [box, line, note, accuracy, time].forEach((el) => el.classList.add('hidden'));
    if (!physics) return;

    const say = (text) => { line.textContent = text; line.classList.remove('hidden'); };
    if (physics.already_warm) return say('The room is already at 18 °C or warmer, so no heating is needed.');

    $('physicsKw').textContent = physics.physics_kw.toFixed(2);
    box.classList.remove('hidden');
    note.classList.remove('hidden');
    if (recommendedKw === null) return say('There is no recommendation to compare with the scientific estimate.');

    time.textContent = physics.minutes_to_target === null
        ? 'not enough to reach 18°C'
        : `${formatMinutes(physics.minutes_to_target)} to 18°C`;
    time.classList.remove('hidden');

    if (physics.agreement_percent === null) return say('The home warms up on its own, so the scientific estimate is 0 kW.');

    const ring = $('accuracyRing');
    $('accuracyValue').textContent = `${physics.agreement_percent}%`;
    ring.classList.toggle('accuracy-ring--good', physics.agreement_percent >= 80);
    ring.classList.toggle('accuracy-ring--poor', physics.agreement_percent <= 50);
    ring.setAttribute('aria-label', `Accuracy ${physics.agreement_percent} percent`);
    accuracy.classList.remove('hidden');
    ring.style.setProperty('--p', 0);
    // fill the ring once it is on screen
    requestAnimationFrame(() => requestAnimationFrame(() => ring.style.setProperty('--p', physics.agreement_percent)));
}

function showResult(data) {
    const hasEnergy = data.recommended_kw !== null && data.recommended_kw !== undefined;
    $('resultEnergy').textContent = hasEnergy ? Number(data.recommended_kw).toFixed(2) : 'No recommendation';
    $('resultEnergy').classList.toggle('result-empty', !hasEnergy);
    $('resultUnit').classList.toggle('hidden', !hasEnergy);
    $('progressBar').style.width = '100%';
    $('progressinfo').textContent = 'Completed – 100%';
    $('resultHours').textContent = data.models ? [data.models.regression, data.models.classifier].filter(Boolean).join(' + ') || '–' : '–';
    $('resultTotal').textContent = hasEnergy ? Number(data.recommended_kw).toFixed(2) : '–';  // one hour at the recommended power
    showPhysics(data.physics, hasEnergy ? Number(data.recommended_kw).toFixed(2) : null);

    // Efficiency of the recommended power, from the classifier
    const tag = $('efficiencyTag');
    tag.className = 'efficiency-tag hidden';
    if (hasEnergy && data.efficiency && Number(data.recommended_kw) > 0) {
        tag.textContent = data.efficiency;
        tag.classList.add(`efficiency-tag--${data.efficiency.split('-')[0].toLowerCase()}`);
        tag.classList.remove('hidden');
    }
    $('resultLog').textContent = (data.log_messages || []).join('\n');
    $('dataBoxes').classList.remove('hidden');
    $('dataBoxes').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}
