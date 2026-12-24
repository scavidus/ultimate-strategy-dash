"""RaceRoom's shared memory ("$R3E"), as ctypes structs.

From the game's published header, `r3e.h` version 3.6
(github.com/kwstudios-sweden/r3e-api, sample-c/src). Packed to one byte, so
each field follows the last with no padding. The header says where the car
array starts (`all_drivers_offset`) and how big one entry is
(`driver_data_size`): `layout_problems` checks both against the struct below
before anything is read.
"""
from __future__ import annotations

import ctypes
from ctypes import c_double as f64, c_float as f32, c_int32 as i32, c_ubyte

NAME = "$R3E"
VERSION_MAJOR = 3
NUM_DRIVERS = 128


def _s(name, fields):
    return type(name, (ctypes.Structure,), {"_pack_": 1, "_fields_": fields})


Vec3f = _s("Vec3f", [("x", f32), ("y", f32), ("z", f32)])
Vec3d = _s("Vec3d", [("x", f64), ("y", f64), ("z", f64)])
Orif = _s("Orif", [("pitch", f32), ("yaw", f32), ("roll", f32)])
SectorStarts = _s("SectorStarts", [("s1", f32), ("s2", f32), ("s3", f32)])
PlayerData = _s("PlayerData", [
    ("user_id", i32), ("game_simulation_ticks", i32),
    ("game_simulation_time", f64)]
    + [(n, Vec3d) for n in (
        "position", "velocity", "local_velocity", "acceleration",
        "local_acceleration", "orientation", "rotation", "angular_acceleration",
        "angular_velocity", "local_angular_velocity", "local_g_force")]
    + [(n, f64) for n in (
        "steering_force", "steering_force_percentage", "engine_torque",
        "current_downforce", "voltage", "ers_level", "power_mgu_h",
        "power_mgu_k", "torque_mgu_k")]
    + [(n, f64 * 4) for n in (
        "suspension_deflection", "suspension_velocity", "camber", "ride_height")]
    + [(n, f64) for n in (
        "front_wing_height", "front_roll_angle", "rear_roll_angle",
        "third_front_deflection", "third_front_velocity",
        "third_rear_deflection", "third_rear_velocity",
        "unused1", "unused2", "unused3")])
Flags = _s("Flags", [
    ("yellow", i32), ("yellow_caused_it", i32), ("yellow_overtake", i32),
    ("yellow_positions_gained", i32), ("sector_yellow", i32 * 3),
    ("closest_yellow_distance", f32), ("blue", i32), ("black", i32),
    ("green", i32), ("checkered", i32), ("white", i32),
    ("black_and_white", i32)])
CarDamage = _s("CarDamage", [(n, f32) for n in (
    "engine", "transmission", "aerodynamics", "suspension", "unused1", "unused2")])
Penalties = _s("Penalties", [(n, f32) for n in (
    "drive_through", "stop_and_go", "pit_stop", "time_deduction", "slow_down")])
Drs = _s("Drs", [(n, i32) for n in (
    "equipped", "available", "activations_left", "engaged")])
PushToPass = _s("PushToPass", [
    ("available", i32), ("engaged", i32), ("amount_left", i32),
    ("engaged_time_left", f32), ("wait_time_left", f32)])
TireTemp = _s("TireTemp", [("current", f32 * 3), ("optimal", f32),
                           ("cold", f32), ("hot", f32)])
BrakeTemp = _s("BrakeTemp", [(n, f32) for n in (
    "current", "optimal", "cold", "hot")])
AidSettings = _s("AidSettings", [(n, i32) for n in (
    "abs", "tc", "esp", "countersteer", "cornering")])
DriverInfo = _s("DriverInfo", [("name", c_ubyte * 64)] + [(n, i32) for n in (
    "car_number", "class_id", "model_id", "team_id", "livery_id",
    "manufacturer_id", "user_id", "slot_id", "class_performance_index",
    "engine_type")] + [(n, f32) for n in (
    "car_width", "car_length", "rating", "reputation", "unused1", "unused2")])
DriverData = _s("DriverData", [
    ("info", DriverInfo), ("finish_status", i32), ("place", i32),
    ("place_class", i32), ("lap_distance", f32), ("lap_distance_fraction", f32),
    ("position", Vec3f), ("track_sector", i32), ("completed_laps", i32),
    ("current_lap_valid", i32), ("lap_time_current_self", f32),
    ("sector_time_current_self", f32 * 3), ("sector_time_previous_self", f32 * 3),
    ("sector_time_best_self", f32 * 3), ("time_delta_front", f32),
    ("time_delta_behind", f32), ("pitstop_status", i32), ("in_pitlane", i32),
    ("num_pitstops", i32), ("penalties", Penalties), ("car_speed", f32),
    ("tire_type_front", i32), ("tire_type_rear", i32),
    ("tire_subtype_front", i32), ("tire_subtype_rear", i32),
    ("base_penalty_weight", f32), ("aid_penalty_weight", f32),
    ("drs_state", i32), ("ptp_state", i32), ("virtual_energy", f32),
    ("penalty_type", i32), ("penalty_reason", i32), ("engine_state", i32),
    ("orientation", Vec3f), ("start_group", i32), ("start_phase", i32),
    ("formation_slot", i32)])

_HEAD = [(n, i32) for n in (
    "version_major", "version_minor", "all_drivers_offset", "driver_data_size",
    "game_mode", "game_paused", "game_in_menus", "game_in_replay",
    "game_using_vr", "game_player_in_garage")] + [
    ("player", PlayerData), ("track_name", c_ubyte * 64),
    ("layout_name", c_ubyte * 64), ("track_id", i32), ("layout_id", i32),
    ("layout_length", f32), ("sector_start_factors", SectorStarts),
    ("race_session_laps", i32 * 3), ("race_session_minutes", i32 * 3),
    ("event_index", i32), ("session_type", i32), ("session_iteration", i32),
    ("session_length_format", i32), ("session_pit_speed_limit", f32),
    ("session_phase", i32), ("start_lights", i32), ("tire_wear_active", i32),
    ("fuel_use_active", i32), ("number_of_laps", i32),
    ("session_time_duration", f32), ("session_time_remaining", f32),
    ("max_incident_points", i32), ("start_mode", i32),
    ("start_group_count", i32), ("pit_window_status", i32),
    ("pit_window_start", i32), ("pit_window_end", i32), ("in_pitlane", i32),
    ("pit_menu_selection", i32), ("pit_menu_state", i32 * 12),
    ("pit_state", i32), ("pit_total_duration", f32),
    ("pit_elapsed_time", f32), ("pit_action", i32), ("num_pitstops", i32),
    ("pit_min_duration_total", f32), ("pit_min_duration_left", f32),
    ("flags", Flags), ("position", i32), ("position_class", i32),
    ("finish_status", i32), ("cut_track_warnings", i32),
    ("penalties", Penalties), ("num_penalties", i32), ("completed_laps", i32),
    ("current_lap_valid", i32), ("track_sector", i32), ("lap_distance", f32),
    ("lap_distance_fraction", f32), ("lap_time_best_leader", f32),
    ("lap_time_best_leader_class", f32),
    ("session_best_lap_sector_times", f32 * 3), ("lap_time_best_self", f32),
    ("sector_time_best_self", f32 * 3), ("lap_time_previous_self", f32),
    ("sector_time_previous_self", f32 * 3), ("lap_time_current_self", f32),
    ("sector_time_current_self", f32 * 3), ("lap_time_delta_leader", f32),
    ("lap_time_delta_leader_class", f32), ("time_delta_front", f32),
    ("time_delta_behind", f32), ("time_delta_best_self", f32),
    ("best_individual_sector_time_self", f32 * 3),
    ("best_individual_sector_time_leader", f32 * 3),
    ("best_individual_sector_time_leader_class", f32 * 3),
    ("incident_points", i32), ("lap_valid_state", i32), ("prev_lap_valid", i32),
    ("discharge_rate", f32), ("brake_regen", f32), ("unused1", f32),
    ("vehicle_info", DriverInfo), ("player_name", c_ubyte * 64),
    ("control_type", i32), ("car_speed", f32), ("engine_rps", f32),
    ("max_engine_rps", f32), ("upshift_rps", f32), ("gear", i32),
    ("num_gears", i32), ("car_cg_location", Vec3f), ("car_orientation", Orif),
    ("local_acceleration", Vec3f), ("total_mass", f32), ("fuel_left", f32),
    ("fuel_capacity", f32), ("fuel_per_lap", f32),
    ("virtual_energy_left", f32), ("virtual_energy_capacity", f32),
    ("virtual_energy_per_lap", f32), ("engine_temp", f32),
    ("engine_oil_temp", f32), ("fuel_pressure", f32),
    ("engine_oil_pressure", f32), ("turbo_pressure", f32), ("throttle", f32),
    ("throttle_raw", f32), ("brake", f32), ("brake_raw", f32), ("clutch", f32),
    ("clutch_raw", f32), ("steer_input_raw", f32),
    ("steer_lock_degrees", i32), ("steer_wheel_range_degrees", i32),
    ("aid_settings", AidSettings), ("drs", Drs), ("pit_limiter", i32),
    ("push_to_pass", PushToPass), ("brake_bias", f32),
    ("drs_activations_total", i32), ("ptp_activations_total", i32),
    ("battery_soc", f32), ("water_left", f32), ("abs_setting", i32),
    ("headlights", i32), ("steer_wheel_max_rotation", i32), ("tire_type", i32),
    ("tire_rps", f32 * 4), ("tire_speed", f32 * 4), ("tire_grip", f32 * 4),
    ("tire_wear", f32 * 4), ("tire_flatspot", i32 * 4),
    ("tire_pressure", f32 * 4), ("tire_dirt", f32 * 4),
    ("tire_temp", TireTemp * 4), ("tire_type_front", i32),
    ("tire_type_rear", i32), ("tire_subtype_front", i32),
    ("tire_subtype_rear", i32), ("brake_temp", BrakeTemp * 4),
    ("brake_pressure", f32 * 4), ("traction_control_setting", i32),
    ("engine_map_setting", i32), ("engine_brake_setting", i32),
    ("traction_control_percent", f32), ("tire_on_mtrl", i32 * 4),
    ("tire_load", f32 * 4), ("car_damage", CarDamage), ("num_cars", i32)]
Head = _s("Head", _HEAD)
Shared = _s("Shared", _HEAD + [
    ("drivers", DriverData * NUM_DRIVERS),
    ("formation_speed_limit", f32), ("formation_pace_floor", f32),
    ("start_corridor_lap_distance", f32), ("formation_side", i32),
    ("formation_follow_slot_id", i32), ("pitlane_start_delay_remaining", f32),
    ("start_penalty_pending", i32)])

DRIVERS_OFFSET = Shared.drivers.offset
NUM_CARS_OFFSET = Shared.num_cars.offset


def text(raw) -> str:
    return bytes(raw).split(b"\0", 1)[0].decode("utf-8", "replace").strip()


def layout_problems(head) -> list[str]:
    """What does not match the header this was built from; [] when it all does."""
    out = []
    if head.version_major != VERSION_MAJOR:
        out.append(f"RaceRoom memory version {head.version_major}."
                   f"{head.version_minor}, built for {VERSION_MAJOR}.x")
    if head.driver_data_size != ctypes.sizeof(DriverData):
        out.append(f"a car is {head.driver_data_size} bytes, expected "
                   f"{ctypes.sizeof(DriverData)}")
    # The header's comment calls it the offset to num_cars; check against both.
    if head.all_drivers_offset not in (DRIVERS_OFFSET, NUM_CARS_OFFSET):
        out.append(f"the cars start at byte {head.all_drivers_offset}, expected "
                   f"{DRIVERS_OFFSET}")
    return out
