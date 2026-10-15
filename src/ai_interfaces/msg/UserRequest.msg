# Backend assigns IDs before the model call. A session ID alone is not authorization.
string request_id
string session_id
string text
# Latest time at which this request may start navigation, not a trip timeout.
builtin_interfaces/Time valid_until
