from homeassistant.helpers.entity import EntityCategory
from homeassistant.components.sensor import SensorEntity,SensorDeviceClass,SensorStateClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.device_registry import DeviceInfo
from .const import DOMAIN
import math
STATUS=[
 ("gesamtverbrauch","Gesamtverbrauch","m³",SensorDeviceClass.WATER,SensorStateClass.TOTAL_INCREASING),
 ("durchfluss","Durchfluss","L/h",SensorDeviceClass.VOLUME_FLOW_RATE,SensorStateClass.MEASUREMENT),
 ("druck","Druck","bar",SensorDeviceClass.PRESSURE,SensorStateClass.MEASUREMENT),
 ("temperatur","Temperatur","°C",SensorDeviceClass.TEMPERATURE,SensorStateClass.MEASUREMENT),
 ("backup_batterie","Backup Batterie","%",SensorDeviceClass.BATTERY,SensorStateClass.MEASUREMENT),
 ("fehlercode","Fehlercode",None,None,None),
 ("ereigniscode","Ereigniscode",None,None,None),
 ("firmware","Firmware",None,None,None)]
CONTROL=[("valvepos","Ventilzustand",{"0":"Geschlossen","1":"Offen"}),("opmode","Anwesenheit Ist",{"0":"Abwesend","1":"Anwesend"}),("deact","Deaktivierung",{"0":"Aus","1":"Temporär","2":"Permanent"})]
async def async_setup_entry(hass,entry,async_add_entities):
    c=entry.runtime_data
    async_add_entities([RehauProbe(c,entry),*[RehauReading(c,entry,*d) for d in STATUS],*[RehauControl(c,entry,*d) for d in CONTROL],RehauSettings(c,entry),*[RehauSettingValue(c,entry,*d) for d in SETTINGS]])
class Base(CoordinatorEntity,SensorEntity):
    _attr_has_entity_name=True
    def __init__(self,coordinator,entry,key,name):
        super().__init__(coordinator);self._attr_name=name;self._attr_unique_id=f"{entry.unique_id}_{key}"
        self._attr_device_info=DeviceInfo(identifiers={(DOMAIN,entry.unique_id)},name="REHAU RE.GUARD 2.0",manufacturer="REHAU",model="RE.GUARD 2.0",configuration_url=f"http://{entry.data['host']}/")
class RehauProbe(Base):
    _attr_entity_category=EntityCategory.DIAGNOSTIC
    _attr_icon="mdi:water-check"
    def __init__(self,c,e):super().__init__(c,e,"probe","Schnittstellenstatus")
    @property
    def native_value(self):return "Nicht verfügbar" if len(self.coordinator.data.get("errors",{}))==3 else "Teilweise" if self.coordinator.data.get("errors") or self.coordinator.data["missing"] else "OK"
    @property
    def extra_state_attributes(self):
        return dict(self.coordinator.data)
class RehauReading(Base):
    def __init__(self,c,e,key,name,unit,device_class,state_class):
        super().__init__(c,e,"native_"+key,name);self.key=key;self._attr_native_unit_of_measurement=unit;self._attr_device_class=device_class;self._attr_state_class=state_class
        if key in ("fehlercode","ereigniscode","firmware","backup_batterie"): self._attr_entity_category=EntityCategory.DIAGNOSTIC
    @property
    def available(self):return super().available and "status_values" not in self.coordinator.data.get("errors",{})
    @property
    def native_value(self):
        value=self.coordinator.data["status_values"].get(self.key)
        if self._attr_native_unit_of_measurement is None:return value
        try:
            n=float(str(value).rstrip("% ").replace(",","."));return n if math.isfinite(n) else None
        except (ValueError,TypeError):return None
class RehauControl(Base):
    _attr_entity_category=EntityCategory.DIAGNOSTIC
    def __init__(self,c,e,key,name,labels):
        super().__init__(c,e,"native_"+key,name);self.key=key;self.labels=labels
    @property
    def available(self):return super().available and "control" not in self.coordinator.data.get("errors",{})
    @property
    def native_value(self):return self.labels.get(self.coordinator.data["control"].get(self.key))
class RehauSettings(Base):
    _attr_entity_category=EntityCategory.DIAGNOSTIC
    _attr_icon="mdi:tune"
    def __init__(self,c,e):super().__init__(c,e,"native_configuration","Gerätekonfiguration")
    @property
    def native_value(self):return "Nicht verfügbar" if "configuration" in self.coordinator.data.get("errors",{}) else "OK" if not self.coordinator.data["missing"] else "Teilweise"
    @property
    def extra_state_attributes(self):return {"values":self.coordinator.data["configuration"],"missing":self.coordinator.data["missing"],"fetched_at":self.coordinator.data["fetched_at"] if "configuration" not in self.coordinator.data.get("errors",{}) else None,"diagnostic":self.coordinator.data.get("errors",{}).get("configuration")}

SETTINGS=[
    ("presflow","Grenzwert Anwesend Durchfluss (Rohwert)",None),
    ("presvol","Grenzwert Anwesend Volumen","L"),
    ("prestime","Grenzwert Anwesend Dauer","min"),
    ("absflow","Grenzwert Abwesend Durchfluss (Rohwert)",None),
    ("absvol","Grenzwert Abwesend Volumen","L"),
    ("abstime","Grenzwert Abwesend Dauer","min"),
    ("deactime","Temporäre Deaktivierung Dauer","h"),
    ("amtime","Abwesenheitsautomatik Dauer","h"),
    ("amchange","Abwesenheitsautomatik",None),
    ("amreact","Abwesenheitsautomatik Reaktion",None),
]
class RehauSettingValue(Base):
    _attr_entity_category=EntityCategory.DIAGNOSTIC
    def __init__(self,c,e,key,name,unit):
        super().__init__(c,e,"setting_"+key,name);self.key=key;self._attr_native_unit_of_measurement=unit
    @property
    def available(self):
        return super().available and self.key in self.coordinator.data.get("configuration",{})
    @property
    def native_value(self):
        v=self.coordinator.data.get("configuration",{}).get(self.key)
        if self.key=="amchange":return {"0":"Aus","1":"Ein"}.get(v)
        if self.key=="amreact":return {"0":"Abwesend","1":"Ventil schließen"}.get(v)
        return v
