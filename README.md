# CoBo Rate Logger

This service reads CoBo serial output from `/dev/ttyUSB0` at `115200` baud, extracts lines like:

```text
>>>      93.8 Mb/s    1225.3 intr/s     83937 intr.   0.00% mem. occupied  ;  1 min 13 s since
```

and appends samples to a CSV file.

Default output when started from this directory:

```text
data/cobo_rate_ttyUSB0.csv
```

CSV columns:

```text
timestamp_utc,mbps,intr_per_s,total_intr,mem_occupied_pct,run_time,run_time_seconds,raw_line
```

## Test Manually

Stop `minicom` first, because only one process should read `/dev/ttyUSB0`.

```bash
sudo ./cobo_rate_logger.py
```

By default this lists `/dev/ttyUSB*` devices and asks which one to use.

For a run-specific output file:

```bash
sudo ./cobo_rate_logger.py --run 34
```

That writes to:

```text
data/cobo_rate_ttyUSB0_34.csv
```

Use `--quiet` to write the CSV without printing matched rate lines.

List available serial devices:

```bash
./cobo_rate_logger.py --list-devices
```

The singular form also works:

```bash
./cobo_rate_logger.py --list-device
```

Choose the serial device interactively:

```bash
sudo ./cobo_rate_logger.py --select-device
```

This is now the default when `--device` is not provided.

## Background Service

Use these scripts to manage `web_service`, which runs both the serial logger and the web monitor:

```bash
./start_web_service
./status_web_service
./stop_web_service
```

The web service starts even when no serial devices are connected. Open the web page, press `Scan`, then use `Connect` or `Disconnect` for each `/dev/ttyUSB*` device.

Check it:

```bash
systemctl status web_service.service
tail -f /home/cens-alpha-00/ai_service/minicom_monitor/data/cobo_rate_ttyUSB0.csv
```

Stop it:

```bash
./stop_web_service
```

Watch the same raw CoBo rate lines while `web_service` is running:

```bash
./watch_logger_output
```

It shows one section per CSV/device and the latest 5 raw lines per file.

Use `--lines 10` to show a different number of recent lines per file.

By default it shows only the most recent run's files. Use `--run 34` to select a specific run.

## Web Monitor

Open this from a browser on the same network:

```text
http://192.168.1.102:8090
```

The web page shows a default `Together` section with recent boards for every connected device and a shared-axis `intr/s` graph. Individual device sections below it show each device's details, table, and graph. The row selector supports `5`, `10`, `20`, `50`, `100`, and `300` recent rows.

To start a new run file from the web page, enter a run number and press `Apply`. Connected devices are restarted onto new files such as:

```text
data/cobo_rate_ttyUSB0_34.csv
data/cobo_rate_ttyUSB1_34.csv
```

Run the combined logger and web monitor manually instead of as a service:

```bash
sudo ./web_service.py --host 0.0.0.0 --port 8090 --rows 20
```

To pre-connect devices at manual startup:

```bash
sudo ./web_service.py --device /dev/ttyUSB0 --device /dev/ttyUSB1 --host 0.0.0.0 --port 8090 --rows 20
```
