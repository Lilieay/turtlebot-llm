# Sender-side observation only; does not confirm Robot acceptance or movement.
uint8 SENT=1
uint8 UNKNOWN=2

builtin_interfaces/Time stamp
string request_id
string session_id
string destination_id
uint8 status
