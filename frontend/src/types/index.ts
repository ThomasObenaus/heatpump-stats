export interface CircuitData {
  circuit_id: number;
  supply_temperature?: number;
  pump_status?: string;
}

export interface HeatPumpData {
  timestamp: string;
  outside_temperature?: number;
  return_temperature?: number;
  dhw_storage_temperature?: number;
  compressor_modulation?: number;
  compressor_power_rated?: number;
  compressor_runtime_hours?: number;
  estimated_thermal_power?: number;
  estimated_thermal_power_delta_t?: number;
  // Primary Circuit (Ground Source / Evaporator Side)
  primary_supply_temp?: number;
  primary_return_temp?: number;
  primary_pump_rotation?: number;
  // Secondary Circuit (Condenser Side)
  secondary_supply_temp?: number;
  circulation_pump_active: boolean;
  circuits: CircuitData[];
}

export interface PowerReading {
  timestamp: string;
  power_watts: number;
  voltage?: number;
  current?: number;
  total_energy_wh?: number;
}

export interface SystemStatus {
  heat_pump_online: boolean;
  power_meter_online: boolean;
  database_connected: boolean;
  message: string;
  last_update: string;
  latest_heat_pump_data?: HeatPumpData;
  latest_power_reading?: PowerReading;
}

export interface ChangelogEntry {
  id?: number;
  timestamp: string;
  category: string;
  author: string;
  message: string;
  name?: string;
  details?: string;
}

export interface CreateNoteRequest {
  message: string;
}

export interface Tariff {
  valid_from: string; // ISO date (YYYY-MM-DD)
  price_ct_per_kwh: number;
}
