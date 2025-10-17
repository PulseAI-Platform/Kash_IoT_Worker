config_text = '''
{
  "wifi_ssid": “WIFISSID”,
  "wifi_password": “WIFIPASSWORD”,
  "POD_URL": "https://probes-NODE-NAME.xyzpulseinfra.com",
  "POD_KEY": "YOUR_POD_KEY",
  "CONFIG_DIGEST_ID": “12821”,
  "CONFIG_DIGEST_TAGS": “automationtest-config”,
  "CONFIG_CACHE_MINUTES": 5,
  "DEVICE": "esp32-c6-01",
  "PROBE_ID": “29”,
  "NODE_NAME": “NODE-NAME,
  "PROBE_KEY": "PROCESS_FILE_KEY"
}
'''
with open("/config.json", "w") as f:
    f.write(config_text)
