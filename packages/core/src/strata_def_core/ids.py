import os
import time
import uuid

## Number of random bits after the version field (field rand_a of RFC 9562).
_RAND_A_BITS = 12

## Number of random bits after the variant field (field rand_b of RFC 9562).
_RAND_B_BITS = 62

## Version number written into a UUID version 7.
_VERSION = 0x7

## Two-bit variant "10" of RFC 9562.
_VARIANT_RFC = 0b10


#### Creates a new id for a scan or a database row: a UUID version 7 as defined by RFC 9562.
#### Needs the system clock and the operating system's random source.
#### Puts the Unix time in milliseconds into the top 48 bits, then the version 7, 12 random
#### bits, the RFC variant and 62 random bits; ids created in later milliseconds sort higher.
#### Returns the uuid.UUID.
def new_uuid7() -> uuid.UUID:
    ## Current Unix time in whole milliseconds, kept to 48 bits.
    unix_ms = (time.time_ns() // 1_000_000) & ((1 << 48) - 1)
    ## 80 random bits; the lower 74 are shared out between rand_a and rand_b.
    random_bits = int.from_bytes(os.urandom(10), "big")
    ## 12 random bits above rand_b.
    rand_a = (random_bits >> _RAND_B_BITS) & ((1 << _RAND_A_BITS) - 1)
    ## Lower 62 random bits.
    rand_b = random_bits & ((1 << _RAND_B_BITS) - 1)
    # Layout from the most significant bit: 48 time, 4 version, 12 rand_a, 2 variant, 62 rand_b.
    ## The 128-bit value of the id.
    value = (
        unix_ms << 80
        | _VERSION << 76
        | rand_a << (_RAND_B_BITS + 2)
        | _VARIANT_RFC << _RAND_B_BITS
        | rand_b
    )
    return uuid.UUID(int=value)
