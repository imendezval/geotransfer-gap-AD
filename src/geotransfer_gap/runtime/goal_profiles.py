"""Named, versioned native goal parameters for evaluation environments.

The native goal predicate needs distance < goal_radius AND speed <= goal_speed.
A profile is always chosen explicitly (CLI flag or manifest row field); it is
never inferred from speed or dataset. Absent means DEFAULT_PROFILE.
"""

DEFAULT_PROFILE = "urban_v1"

PROFILES = {
    # Historical evaluation behaviour: a goal only counts at <= 20 m/s.
    "urban_v1": {"goal_radius": 2.0, "goal_speed": 20.0},
    # Training value: effectively no speed cap, so highway goals can be reached.
    "highway_v1": {"goal_radius": 2.0, "goal_speed": 100.0},
}


def get_profile(name):
    """Return a copy of the named profile's native parameters."""
    if not isinstance(name, str) or name not in PROFILES:
        raise ValueError(
            f"unknown goal profile {name!r}; known profiles: {', '.join(sorted(PROFILES))}"
        )
    return dict(PROFILES[name])


def resolve_goal_profile(cli_name, row_name):
    """Combine the CLI flag and a manifest row field; disagreement is an error."""
    if cli_name is not None and row_name is not None and cli_name != row_name:
        raise ValueError(
            f"--goal-profile {cli_name} disagrees with the manifest row goal_profile {row_name}"
        )
    name = cli_name if cli_name is not None else row_name
    if name is None:
        return DEFAULT_PROFILE
    get_profile(name)
    return name


def profile_record(name):
    """Sidecar content: the profile name and the exact values it applies."""
    return {"goal_profile": name, **get_profile(name)}
