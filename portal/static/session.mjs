
const CAP = 2500;
const STALL_MS = 300;
const LOW_BUFFER_S = 0.12;
const CACHE_ELIGIBLE = new Set(["HIT", "MISS", "EXPIRED", "REVALIDATED", "STALE", "UPDATING"]);

export function deliveryTotals(rows) {
  const stages = Object.fromEntries(["network", "browser-cache", "unconfirmed"].map(
    key => [key, {requests: 0, bytes: null}]));
  let hit = 0, miss = 0, eligible = 0, hitBytes = 0, eligibleBytes = 0;
  for (const row of rows) {
    const stage = stages[row.transport] ?? stages.unconfirmed;
    stage.requests++;
    if (Number.isFinite(row.bytes)) stage.bytes = (stage.bytes ?? 0) + row.bytes;
    if (row.transport !== "network" || row.error || row.status !== 200 || !CACHE_ELIGIBLE.has(row.cache_status)) continue;
    eligible++;
    eligibleBytes += row.bytes ?? 0;
    if (row.cache_status === "HIT") { hit++; hitBytes += row.bytes ?? 0; }
    if (row.cache_status === "MISS") miss++;
  }
  return {stages, eligible, hits: eligible ? hit : null, misses: eligible ? miss : null,
    request_hit_percent: eligible ? hit * 100 / eligible : null,
    byte_hit_percent: eligibleBytes ? hitBytes * 100 / eligibleBytes : null};
}

export function continuousBuffer(ranges, position) {
  for (let i = 0; i < ranges.length; i++) {
    if (ranges.start(i) <= position && ranges.end(i) >= position) {
      return ranges.end(i) - position;
    }
  }
  return 0;
}

export class Session {
  constructor(fields, start = performance.now()) {
    this.start = start;
    this.utc = new Date(performance.timeOrigin + start).toISOString();
    this.fields = fields;
    this.events = [];
    this.peerEvents = new Set();
    this.requests = [];
    this.series = [];
    this.seriesAt = -Infinity;
    this.droppedEvents = 0;
    this.droppedRequests = 0;
    this.firstPlaying = null;
    this.firstFrame = null;
    this.active = 0;
    this.mediaSeconds = 0;
    this.bitrateSeconds = 0;
    this.weightedBits = 0;
    this.stalls = [];
    this.qualityChanges = 0;
    this.requested = fields.quality;
    this.downloaded = null;
    this.presented = null;
    this.resolution = null;
    this.buffer = null;
    this.position = null;
    this.status = "starting";
    this.finished = false;
    this.last = null;
    this.expect = false;
    this.event("start", {}, start, this.utc);
  }

  event(type, values = {}, time = performance.now(), utc = new Date(performance.timeOrigin + time).toISOString()) {
    if (this.events.length >= CAP) {
      this.droppedEvents++;
      return;
    }
    this.events.push({type, offset_ms: time - this.start, utc, ...values});
  }

  peerEvent(row) {
    const epoch = Date.parse(row.utc);
    const now = epoch - performance.timeOrigin;
    if (this.finished || !row.id || !Number.isFinite(now) || now < this.start ||
        this.events.length >= CAP || this.peerEvents.has(row.id)) return false;
    this.peerEvents.add(row.id);
    const {id, utc, type, session_id, run_id, offset_ms, timestamp_utc, ...fields} = row;
    this.event(type, {...fields, actor_session_id:session_id ?? null, actor_run_id:run_id ?? null,
      instrumentation_id:id, producer:"backend"}, now, utc);
    return true;
  }

  addRequest(row) {
    if (this.requests.length >= CAP) {
      this.droppedRequests++;
      return;
    }
    const {started_ms, ...rest} = row;
    this.requests.push({...rest, offset_ms: started_ms - this.start});
  }

  playing(now) {
    if (this.firstPlaying === null) {
      this.firstPlaying = now;
      this.event("first_playing", {}, now);
    } else if (!this.expect || this.pending != null) {
      this.event("playing", {}, now);
    }
    this.expect = true;
    this.status = "playing";
  }

  wait(now, position = this.position, {corroborated = false} = {}) {
    if (this.expect && this.firstPlaying !== null && this.pending == null) {
      this.pending = now;
      this.pendingPosition = position;
      this.event("waiting", {}, now);
    }
    if (this.pending != null && corroborated) this.corroborated = true;
  }

  finishStall(now, reason) {
    if (this.confirmed) {
      const duration = Math.max(0, now - this.pending);
      this.stalls.push(duration);
      this.event("stall_end", {duration_ms: duration, reason}, now);
    }
    this.pending = null;
    this.pendingPosition = null;
    this.confirmed = false;
    this.corroborated = false;
  }

  suspend(type, now) {
    this.finishStall(now, type);
    this.expect = false;
    this.last = null;
    this.status = type;
    this.event(type, {}, now);
  }

  frame(now, quality, width, height) {
    if (!width || !height) return;
    if (this.firstFrame === null) {
      this.firstFrame = now;
      this.event("first_frame", {width, height}, now);
    }
    this.resolution = {width, height};
    if (!quality) {
      this.presented = null;
      return;
    }
    if (this.lastQuality !== quality.profile) {
      const previous = this.lastQuality ?? null;
      if (previous !== null) this.qualityChanges++;
      this.event("quality_presented", {profile: quality.profile, previous, width, height}, now);
      this.lastQuality = quality.profile;
    }
    this.presented = quality;
  }

  sample({now, position, buffer, paused, seeking, rate}) {
    this.buffer = buffer;
    this.position = position;
    if (now - this.seriesAt >= 450 && this.series.length < CAP) {
      this.seriesAt = now;
      const lastSegment = this.requests.findLast(row => row.kind === "segment" && !row.error);
      this.series.push({offset_ms: now-this.start, buffer_s: buffer, bitrate_bps: this.presented?.bitrate ?? null,
        profile: this.presented?.profile ?? null, abr_estimate_bps: this.abrEstimate ?? null,
        goodput_bps: lastSegment?.throughput_bps ?? null});
    }
    const valid = this.expect && !paused && !seeking && rate > 0;
    const last = this.last;
    this.last = valid ? {time: now, position, profile: this.presented?.profile} : null;
    if (!valid || !last) return;

    const delta = position - last.position;
    const wall = (now - last.time) / 1000;
    if (delta > 0.012 && delta <= wall * rate + 0.20) {
      // Sem intervalos de seek e sem contar espera como reprodução ativa.
      this.active += delta / rate;
      this.mediaSeconds += delta;
      if (last.profile && last.profile === this.presented?.profile && this.presented.bitrate > 0) {
        this.bitrateSeconds += delta;
        this.weightedBits += delta * this.presented.bitrate;
      }
      if (this.pending != null && (this.pendingPosition == null || position > this.pendingPosition + 0.012)) {
        this.finishStall(now, "progress");
      }
    } else if (Math.abs(delta) <= 0.012 && (this.corroborated || buffer !== null && buffer <= LOW_BUFFER_S) &&
               this.pending != null && !this.confirmed && now - this.pending >= STALL_MS) {
      this.confirmed = true;
      this.event("stall_start", {from_offset_ms: this.pending - this.start}, now);
    }
  }

  end(status, now = performance.now(), detail) {
    if (this.finished) return;
    this.finishStall(now, status);
    this.expect = false;
    this.status = status;
    this.finished = true;
    this.endedAt = now;
    this.endedUtc = new Date(performance.timeOrigin + now).toISOString();
    this.event(status, detail ? {detail} : {}, now, this.endedUtc);
  }

  summary(now = performance.now()) {
    const started = this.firstPlaying !== null;
    const pending = this.confirmed ? now - this.pending : 0;
    const stallMs = this.stalls.reduce((sum, ms) => sum + ms, pending);
    const denominator = this.active * 1000 + stallMs;
    const segment = this.requests.findLast(r => r.kind === "segment" && !r.error);
    const cache = deliveryTotals(this.requests);
    const byteCounts = Object.values(cache.stages).map(item => item.bytes).filter(Number.isFinite);
    return {
      duration_seconds: ((this.endedAt ?? now) - this.start) / 1000,
      bytes_received: byteCounts.length ? byteCounts.reduce((a,b) => a+b, 0) : null,
      cache_statistics: cache,
      startup_ms: started ? this.firstPlaying - this.start : null,
      first_frame_ms: this.firstFrame === null ? null : this.firstFrame - this.start,
      stall_count: started ? this.stalls.length + (this.confirmed ? 1 : 0) : null,
      stall_seconds: started ? stallMs / 1000 : null,
      active_seconds: started ? this.active : null,
      rebuffering_ratio_percent: started && denominator > 0 ? 100 * stallMs / denominator : null,
      buffer_seconds: this.buffer,
      effective_resolution: this.resolution,
      avg_played_bitrate_bps: this.bitrateSeconds > 0 ? this.weightedBits / this.bitrateSeconds : null,
      bitrate_media_seconds: this.bitrateSeconds,
      media_seconds_sampled: this.mediaSeconds,
      quality_switches: this.lastQuality ? this.qualityChanges : null,
      abr_estimate_bps: this.abrEstimate ?? null,
      last_segment_throughput_bps: segment?.throughput_bps ?? null,
      last_segment_cache_status: segment?.cache_status ?? null,
      request_errors: this.requests.length ? this.requests.filter(r => r.error && r.error !== "cancelled").length : null,
      requested_quality: this.requested, downloaded_quality: this.downloaded,
      played_quality: this.presented?.profile ?? null,
    };
  }

  export() {
    const ids = {run_id: this.fields.run_id, session_id: this.fields.session_id};
    const withIds = row => ({...ids, ...row});
    return {
      schema_version: 1, ...this.fields, started_utc: this.utc, ended_utc: this.endedUtc ?? null,
      status: this.status, incomplete: this.status !== "ended",
      summary: this.summary(), events: this.events.map(withIds), requests: this.requests.map(withIds), series: this.series,
      dropped_events: this.droppedEvents, dropped_requests: this.droppedRequests,
    };
  }
}
