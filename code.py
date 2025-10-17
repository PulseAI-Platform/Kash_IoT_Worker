import time, binascii, json
import wifi, socketpool, ssl
import adafruit_requests

### ------ DEVICE CONFIG LOAD ---------
with open("/config.json") as f:
    CONFIG = json.load(f)

# WiFi connection
wifi.radio.connect(CONFIG["wifi_ssid"], CONFIG["wifi_password"])
pool = socketpool.SocketPool(wifi.radio)
session = adafruit_requests.Session(pool, ssl.create_default_context())
DEVICE = CONFIG.get("DEVICE", "")
print("WiFi OK. IP:", wifi.radio.ipv4_address)
print("CONFIG DEBUG:")
print("  CONFIG_DIGEST_ID:", CONFIG["CONFIG_DIGEST_ID"])
print("  CONFIG_DIGEST_TAGS:", CONFIG["CONFIG_DIGEST_TAGS"])

### ------ UTILS ---------
def fetch_digests_by_tag(tag):
    url = f'{CONFIG["POD_URL"].rstrip("/")}/api/pods/digests?tags={tag}'
    headers = {'X-POD-KEY': CONFIG["POD_KEY"]}
    print(f"[DEBUG] Fetching URL: {url}")
    print(f"[DEBUG] Headers: X-POD-KEY: {CONFIG['POD_KEY'][:10]}...")
    try:
        r = session.get(url, headers=headers)
        print(f"[DEBUG] Response status: {r.status_code}")
        
        # Get JSON directly, don't get .text first
        data = r.json()
        print(f"[DEBUG] JSON parsed successfully")
        print(f"[DEBUG] Response keys: {list(data.keys())}")
        entries = data.get("feedentries", [])
        print(f"[DEBUG] Found {len(entries)} entries")
        if entries:
            print(f"[DEBUG] First entry keys: {list(entries[0].keys())}")
            print(f"[DEBUG] Entry IDs: {[str(e.get('id')) for e in entries[:5]]}")
        return entries
    except Exception as e:
        print(f"[DEBUG] Exception: {e}")
        import traceback
        traceback.print_exc()
        return []

def fetch_digest_content(digest_id, tags):
    print(f"[DEBUG] Looking for digest {digest_id} in tags: {tags}")
    digests = fetch_digests_by_tag(tags)
    for entry in digests:
        entry_id = str(entry.get("id"))
        print(f"[DEBUG] Checking entry ID {entry_id} vs target {digest_id}")
        if entry_id == str(digest_id):
            print(f"[DEBUG] Found matching digest!")
            content = entry.get("content", "")
            print(f"[DEBUG] Content length: {len(content)} chars")
            return content
    print(f"[DEBUG] Digest {digest_id} not found in {len(digests)} entries")
    return None

def post_digest_file(content, tags, filename="result.txt", context_prompt=""):
    url = f"https://probes-{CONFIG['NODE_NAME']}.xyzpulseinfra.com/api/probes/{CONFIG['PROBE_ID']}/run"
    payload = {
        "file": {
            "content": binascii.b2a_base64(content.encode()).decode().strip(),
            "filename": filename,
            "content_type": "text/plain"
        },
        "tags": tags,
        "device": DEVICE,
        "context_prompt": context_prompt
    }
    print(f"[DEBUG] Posting to: {url}")
    print(f"[DEBUG] Tags: {tags}")
    try:
        r = session.post(url, json=payload, headers={"X-PROBE-KEY": CONFIG["PROBE_KEY"]})
        print("POST", tags, "->", r.status_code)
        return r
    except Exception as e:
        print("Pulse POST error:", e)

def parse_iso_timestamp(ts):
    """Parse ISO timestamp without strptime (CircuitPython compatible)"""
    try:
        if ts.endswith("Z"):
            ts = ts[:-1]
        # Handle microseconds - split on '.' and take only the seconds part
        if '.' in ts:
            ts = ts.split('.')[0]
        
        # Manual parsing: "2025-10-16T23:52:56"
        date_part, time_part = ts.split('T')
        year, month, day = map(int, date_part.split('-'))
        hour, minute, second = map(int, time_part.split(':'))
        
        # Use time.mktime with a struct_time tuple
        # struct_time: (year, month, day, hour, minute, second, weekday, yearday, dst)
        time_tuple = (year, month, day, hour, minute, second, 0, 0, 0)
        return time.mktime(time_tuple)
    except Exception as e:
        print(f"[DEBUG] Timestamp parse error for '{ts}': {e}")
        return time.time() - 3600  # Default to 1 hour ago if parse fails

def has_backend_tag(tag, digest_id, lookback_s):
    """Does a lock/done/fail digest exist with content==digest_id, within lookback?"""
    print(f"[DEBUG] Checking backend tag '{tag}' for digest {digest_id}")
    lst = fetch_digests_by_tag(tag)
    now = time.time()
    matches = 0
    for d in lst:
        if str(d.get("content", "")) == str(digest_id):
            matches += 1
            ts = d.get("created_at") or d.get("created") or d.get("timestamp")
            age = now - parse_iso_timestamp(ts) if ts else 999999
            if age < lookback_s:
                print(f"[DEBUG] Found recent match for {digest_id} in tag {tag}")
                return True
    print(f"[DEBUG] Found {matches} total matches, 0 recent matches for {digest_id} in tag {tag}")
    return False

### --- IN-RAM WORK MARKERS ---
CACHE = {}  # Per-boot only

def cache_is_done(key): return CACHE.get(key)
def cache_mark_done(key): CACHE[key] = True

### ------ MAIN LOOP ---------
while True:
    # ===== 1. AGENT CONFIG FETCH/LOAD =====
    print("\n[MAIN] Fetching agent config...")
    agent_cfg = None
    url = f'{CONFIG["POD_URL"].rstrip("/")}/api/pods/digests?tags={CONFIG["CONFIG_DIGEST_TAGS"]}'
    headers = {'X-POD-KEY': CONFIG["POD_KEY"]}
    try:
        print(f"[MAIN] Config fetch URL: {url}")
        resp = session.get(url, headers=headers)
        print(f"[MAIN] Config response status: {resp.status_code}")
        data = resp.json()
        entries = data.get("feedentries", [])
        print(f"[MAIN] Found {len(entries)} config entries")
        
        for i, entry in enumerate(entries):
            entry_id = str(entry.get("id"))
            print(f"[MAIN] Entry {i}: ID={entry_id}, target={CONFIG['CONFIG_DIGEST_ID']}")
            if entry_id == str(CONFIG["CONFIG_DIGEST_ID"]):
                agent_cfg = entry.get("content")
                print(f"[MAIN] Found config! Content length: {len(agent_cfg) if agent_cfg else 0}")
                break
        
        if not agent_cfg:
            print(f"[MAIN] Config digest {CONFIG['CONFIG_DIGEST_ID']} not found in {len(entries)} entries")
            
    except Exception as e:
        print("Error fetching agent config:", e)
        import traceback
        traceback.print_exc()
        
    if not agent_cfg:
        print("No config, waiting 30s")
        time.sleep(30)
        continue
        
    try:
        agent_config = json.loads(agent_cfg)
        print(f"[MAIN] Parsed config with {len(agent_config)} jobs: {list(agent_config.keys())}")
        print(f"[MAIN] Full config: {agent_config}")
    except Exception as e:
        print("Config not valid JSON:", e)
        time.sleep(30)
        continue

    # ===== 2. PROCESS JOBS =====
    for job_name, job_obj in agent_config.items():
        print(f"\n[JOB] Processing job: {job_name}")
        job_type = job_obj.get("type")
        job_conf = job_obj.get("job", {})
        logic_id = job_conf.get("logic_digest_id")
        print(f"[JOB] Type: {job_type}, Logic ID: {logic_id}")
        print(f"[JOB] Full job config: {job_conf}")
        
        if not logic_id:
            print(f"[JOB] No logic_digest_id for {job_name}, skipping")
            continue

        ### === SETUP ===
        if job_type == "setup":
            key = f"setup_done_{job_name}"
            if cache_is_done(key):
                print(f"[SETUP] {job_name} already done")
                continue
            print(f"Running setup for: {job_name}")
            script_code = fetch_digest_content(logic_id, CONFIG["CONFIG_DIGEST_TAGS"])
            if script_code:
                try:
                    env = {}
                    exec(script_code, env)
                    cache_mark_done(key)
                    print(f"[SETUP] {job_name} completed successfully")
                except Exception as e:
                    print("SETUP error:", e)
            else:
                print(f"[SETUP] No script found for {job_name}")

        ### === TASK ===
        elif job_type == "task":
            interval = int(job_conf.get("timing", 3600))
            key = f"last_task_{job_name}"
            nowm = time.monotonic()
            if nowm - CACHE.get(key, 0) > interval:
                print(f"Running task for: {job_name}")
                script_code = fetch_digest_content(logic_id, CONFIG["CONFIG_DIGEST_TAGS"])
                if script_code:
                    try:
                        env = {}
                        exec(script_code, env)
                        print(f"[TASK] {job_name} completed successfully")
                    except Exception as e:
                        print("TASK error:", e)
                else:
                    print(f"[TASK] No script found for {job_name}")
                CACHE[key] = nowm
            else:
                print(f"[TASK] {job_name} not due yet")

        ### === QUEUE ===
        elif job_type == "queue":
            print(f"[QUEUE] Processing queue job: {job_name}")
            queue_tag = job_conf.get("queue_tag")
            lock_tag = job_conf.get("lock_tag", f"{job_name}-lock")
            done_tag = job_conf.get("done_tags", f"{job_name}-done")
            fail_tag = job_conf.get("fail_tags", f"{job_name}-fail")
            lookback_s = int(job_conf.get("lookback", 600))
            timeout_s = int(job_conf.get("timeout", 900))
            retry_failed = str(job_conf.get("retry_failed", "n")).lower() == "y"
            
            print(f"[QUEUE] Config - queue_tag: {queue_tag}, lookback: {lookback_s}s")
            print(f"[QUEUE] Tags - lock: {lock_tag}, done: {done_tag}, fail: {fail_tag}")
            
            if not queue_tag:
                print(f"[QUEUE] ERROR: No queue_tag defined for job {job_name}")
                continue
                
            queue_digests = fetch_digests_by_tag(queue_tag)
            now_abs = time.time()
            
            print(f"[QUEUE] Found {len(queue_digests)} potential work items")
            
            for d in queue_digests:
                digest_id = str(d["id"])
                print(f"\n[QUEUE] Checking work digest: {digest_id}")
                print(f"[QUEUE] Work content: '{d.get('content', '')}'")
                
                ts = d.get("created_at") or d.get("created") or d.get("timestamp")
                print(f"[QUEUE] Timestamp: {ts}")
                if ts:
                    age = now_abs - parse_iso_timestamp(ts)
                    print(f"[QUEUE] Age: {age:.1f}s vs lookback: {lookback_s}s")
                    if age > lookback_s:
                        print(f"[QUEUE] Digest {digest_id} too old, skipping")
                        continue

                localkey = f"{job_name}_done_{digest_id}"
                print(f"[QUEUE] Local cache key: {localkey}")
                if cache_is_done(localkey):
                    print(f"[QUEUE] Digest {digest_id} already processed this boot")
                    continue

                is_done   = has_backend_tag(done_tag, digest_id, timeout_s)
                is_failed = has_backend_tag(fail_tag, digest_id, timeout_s)
                is_locked = has_backend_tag(lock_tag, digest_id, timeout_s)

                print(f"[QUEUE] Status - done: {is_done}, failed: {is_failed}, locked: {is_locked}")

                if is_done:
                    print(f"[QUEUE] Digest {digest_id} already done")
                    continue
                if is_failed and not retry_failed:
                    print(f"[QUEUE] Digest {digest_id} previously failed, skipping (no retry)")
                    continue
                if is_locked:
                    print(f"[QUEUE] Digest {digest_id} is locked, skipping")
                    continue

                # ----------- CLAIM: Post lock -----------
                lock_tags = ",".join([lock_tag, job_name, DEVICE]) if DEVICE else ",".join([lock_tag, job_name])
                print(f"[QUEUE] Claiming digest {digest_id} (posting lock)...")
                post_digest_file(digest_id, lock_tags, filename=f"lock_{digest_id}.txt")
                time.sleep(1)

                # ----------- Confirm Lock -----------
                if not has_backend_tag(lock_tag, digest_id, timeout_s):
                    print(f"[QUEUE] Failed to acquire lock for {digest_id}, skipping")
                    continue

                # ----------- RUN LOGIC -----------
                print(f"[QUEUE] Running script on digest {digest_id}...")
                script_code = fetch_digest_content(logic_id, CONFIG["CONFIG_DIGEST_TAGS"])
                if not script_code:
                    print(f"[QUEUE] No logic script found for {job_name}")
                    continue
                    
                output_content = ""
                tags = done_tag
                try:
                    env = {"input_content": d.get("content", ""), "digest_id": digest_id}
                    exec(script_code, env)
                    output_content = env.get("output_content", "done")
                    tags = done_tag
                    print(f"[QUEUE] Script completed successfully")
                except Exception as e:
                    print(f"[QUEUE] Script fail:", e)
                    output_content = "ERROR: " + str(e)
                    tags = fail_tag
                    
                # ----------- POST RESULT -----------
                post_digest_file(output_content, tags, filename=f"processed_{digest_id}.txt")
                cache_mark_done(localkey)
                print(f"[QUEUE] Digest {digest_id} processing complete")

    print("\n[MAIN] Job loop complete, sleeping 10s...")
    time.sleep(10)