# Switching from Redis 5 to Valkey

The cache (6379), logs (6380) and queues (6381) start empty. No data migration
is needed. Valkey ignores existing Redis dumps and leaves them untouched.
Automatic snapshots and append-only files are disabled. Persistent AIL data
stays in Kvrocks on port 6383.

The [v7.3 update](v7.3/Update.sh) stops the workers and the old `Redis_AIL`
screen first. It builds Valkey if the server or CLI is missing, then starts
Valkey and checks all three ports and Kvrocks before recording the new
version. Let the queues drain before upgrading if you want pending work to
finish. If the build fails, fix the error and rerun the update. AIL stays
stopped until the upgrade succeeds.

With automatic updates enabled, start AIL as usual after pulling v7.3.
If automatic updates are disabled, run the manual updater first.

```bash
./bin/LAUNCH.sh -u
./bin/LAUNCH.sh -l
```

Keep the `Redis_*` and `RedisPubSub` sections in `configs/core.cfg`. AIL uses
the redis-py client for Valkey and Kvrocks. The v7.3 update adds `AIL_VALKEY`
to `AILENV/bin/activate` if missing. It defaults to `$AIL_HOME/valkey/src`.
Set `AIL_VALKEY` to a directory containing `valkey-server` and `valkey-cli`
to use an existing installation.

`./bin/LAUNCH.sh --launchValkey` (`-lv`) starts only the `Valkey_AIL` screen.
Use `--launchValkeyVerify` (`-lvv`) to wait for all three ports to answer
`PING`. The old `-lr`, `-lrv`, `--launchRedis` and `--launchRedisVerify`
options still work.
