# Subtitle creation time. Expiry is stamp + ttl.
builtin_interfaces/Time stamp
# Reference only sources used in text; otherwise use an empty string.
string request_id
string observation_id
# Empty text with zero ttl clears the current subtitle immediately.
string text
# Nonnegative; expiry must not exceed the freshness of the sources used.
builtin_interfaces/Duration ttl
