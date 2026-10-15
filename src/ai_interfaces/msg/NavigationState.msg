# Timestamp of the state confirmed by Robot, not the subscriber's receive time.
builtin_interfaces/Time stamp
# Empty when no request or destination applies.
string request_id
string destination_id
# NOT_READY, READY, NAVIGATING, ARRIVED, RETURNING_HOME, HOME, CANCELED, FAILED, UNKNOWN.
string phase
bool ready_for_goal
# Metres remaining; -1 when unavailable.
float32 distance_remaining_m
# 0 means no error. Interpret together with phase and the Action terminal status.
uint16 error_code
string error_msg
