// DeltaX-CFD — geographic input preparation for one territory of the master
// Generate fresh input: python cfd/run_geographic_pilot.py --gee-script --territory <ID>
// Paste the generated standalone script into https://code.earthengine.google.com/.
// The generator supplies masterCooperatives from the canonical DeltaX master.
// Computational domain is not the cooperative's legal boundary.
if (typeof masterCooperatives === 'undefined') {
  throw new Error('Generate the standalone script from the DeltaX master first.');
}
var cooperative = ee.Feature(masterCooperatives.first());
var territory = cooperative.getString('id').getInfo().replace(/[^A-Za-z0-9]/g, '');
var reference = ee.Geometry.Point(ee.List([
  cooperative.getNumber('lon'), cooperative.getNumber('lat')
]));
var domain = reference.buffer(8000).bounds(1); // temporary 16 km window, NOT a cadastral area
var cadastralAsset = ''; // replace only with verified full cooperative polygon
var start = '2026-09-01', end = '2026-10-01'; // historical test window
var dem = ee.Image('USGS/SRTMGL1_003').select('elevation');
var cover = ee.ImageCollection('ESA/WorldCover/v200').first().select('Map');
var dw = ee.ImageCollection('GOOGLE/DYNAMICWORLD/V1').filterBounds(domain).filterDate(start,end);
var wind = ee.ImageCollection('ECMWF/ERA5_LAND/HOURLY').filterDate(start,end)
 .select(['u_component_of_wind_10m','v_component_of_wind_10m','temperature_2m','dewpoint_temperature_2m','total_precipitation_hourly']);
Map.setOptions('SATELLITE');
Map.centerObject(domain);
Map.addLayer(dem.clip(domain),{min:300,max:1700,palette:['183d25','a1b45e','d9c5a4','ffffff']},'Elevation SRTM 30m',false);
Map.addLayer(cover.clip(domain),{min:10,max:100},'WorldCover 2021',false);
Map.addLayer(dw.select('label').mode().clip(domain),{min:0,max:8,palette:['419bdf','397d49','88b053','7a87c6','e49635','dfc35a','c4281b','a59b8f','b39fe1']},'Dynamic World Sep 2026',false);
Map.addLayer(ee.FeatureCollection([ee.Feature(reference,{name:territory})]),{color:'yellow'},'Reference locations');
Map.addLayer(ee.FeatureCollection([ee.Feature(domain)]).style({color:'00ffff',fillColor:'00000000',width:2}),{},'Temporary computational domain');
if(cadastralAsset){var parcels=ee.FeatureCollection(cadastralAsset); Map.addLayer(parcels.style({color:'ffffff',fillColor:'00000000'}),{},'Verified cooperative limits'); print('Verified union hectares',parcels.geometry().area(1).divide(10000));}
else {print('BOUNDARY_PENDING: no verified cooperative polygon. Do not report cooperative area or parcel results.');}
print('Dynamic World scenes',dw.size()); print('ERA5 hours',wind.size()); print('Regional wind input ~11 km; not a local wind measurement.');
var gridCRS=ee.Number(cooperative.getNumber('lon')).add(180).divide(6).floor().add(32601).format('EPSG:%d').getInfo(); // UTM zone of the territory, northern hemisphere
Export.image.toDrive({image:dem.clip(domain).toFloat(),description:'DX_CFD_'+territory+'_DEM',region:domain,scale:30,crs:gridCRS,maxPixels:1e9});
Export.image.toDrive({image:cover.clip(domain).toInt16(),description:'DX_CFD_'+territory+'_WorldCover',region:domain,scale:10,crs:gridCRS,maxPixels:1e9});
Export.image.toDrive({image:dw.select('label').mode().clip(domain).toInt16(),description:'DX_CFD_'+territory+'_DynamicWorld_202609',region:domain,scale:10,crs:gridCRS,maxPixels:1e9});
var samples=ee.FeatureCollection(wind.toList(wind.size()).map(function(item){var im=ee.Image(item);var vals=im.reduceRegion({reducer:ee.Reducer.mean(),geometry:domain,scale:11132,maxPixels:1e6});return ee.Feature(null,vals).set('utc',im.date().format('YYYY-MM-dd HH:mm','UTC'));}));
Export.table.toDrive({collection:samples,description:'DX_CFD_'+territory+'_ERA5_202609',fileFormat:'CSV'});
// Missing values stay missing. Do not fill missing pixels with zero.
// Next stage: verified buildings/vegetation height, roughness, terrain mesh and numerical CFD validation.
