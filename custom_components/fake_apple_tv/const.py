"""Constants for TV Remote Bridge."""

DOMAIN = "fake_apple_tv"

CONF_ENTITY = "entity_id"
CONF_NAME = "name"
CONF_PIN = "pin"
CONF_INPUTS = "inputs"

CONF_POWER_BUTTON = "power_button"
CONF_WAKE_METHOD = "wake_method"
CONF_WAKE_ON_ANY_BUTTON = "wake_on_any_button"
CONF_WOL_MAC = "wol_mac"
CONF_WOL_BROADCAST = "wol_broadcast"
CONF_VERBOSE = "verbose"  # log connections and button presses at INFO instead of DEBUG

# What the Remote's Power button does.
POWER_TOGGLE = "toggle"  # off -> wake, on -> turn off
POWER_OFF_ONLY = "off_only"
POWER_WAKE_ONLY = "wake_only"
POWER_IGNORE = "ignore"
POWER_ACTIONS = {
    POWER_TOGGLE: "Toggle: wake the TV if it is off, turn it off if it is on",
    POWER_OFF_ONLY: "Turn off only",
    POWER_WAKE_ONLY: "Wake only",
    POWER_IGNORE: "Do nothing",
}

# How a sleeping TV is woken.
WAKE_BOTH = "wol_and_service"  # wake-on-LAN, plus the integration's turn_on
WAKE_WOL = "wol"
WAKE_SERVICE = "service"
WAKE_METHODS = {
    WAKE_BOTH: "Wake-on-LAN and the integration's turn on",
    WAKE_WOL: "Wake-on-LAN only",
    WAKE_SERVICE: "Integration's turn on only (no wake-on-LAN)",
}

DEFAULT_BROADCAST = "255.255.255.255"
