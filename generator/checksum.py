import hashlib


def key_hash(key: int) -> int:
    """First 15 hex digits of md5 of the key's text form.

    60 bits per key keeps a sum over 2^67 keys inside NUMBER(38,0) / decimal(38,0). Spark computes the same value
    with conv(substr(md5(cast(key as string)), 1, 15), 16, 10), Snowflake with md5(to_varchar(key)).
    """
    return int(hashlib.md5(str(key).encode()).hexdigest()[:15], 16)
