This is a very minimal implementation of a kash automation worker for circuitpython.

It was tested with an adafruit feather esp32-c6 (risc v) but should work with any other adafruit device/still work with micropython if you switch requests libraries in code.py

To set this up install mpremote via pip and locate the path to your device, once located, run:

mpremoteconnect [path to your device]

press enter to go to the REPL

copy your updated contents from config_setup.txt or apply_config.py and run them in the REPL

run the commands in adafruit_connection_manager_b64.txt and adafruit_requests_b64.txt (or upload the mpy files through adafruit's web tool - I just didn't feel like using it)

control + x to exit the current session

mpremote connect [path to your device] cp code.py :/code.py

restart your device by un/re-plugging it or by pressing the restart button

If your keys/wifi/node information are correct you should see it start to pull config information/attempting to pull digests

Note: You will have to install and manage additional dependencies for more advanced workflows/things that involve gpio.