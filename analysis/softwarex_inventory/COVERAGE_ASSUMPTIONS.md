# BC1060 coverage assumptions

The overrides apply to the SoftwareX example. The package's default input
tables retain their historical values. The new entries describe one
representative scenario. They are not national mean payloads or observed
2017 fleet activity.

The production table names soybeans in the plural. The generated inputs use
that name in the equipment budgets and chemical distributions so the rows
join to production.

## Tillage dust

The 2017 National Emissions Inventory uses 4.8 lb per acre-pass multiplied by
the particle-size fraction (0.21 for PM10 or 0.042 for PM2.5), soil silt
percent raised to 0.6, and annual tillage passes. Use EPA's soybean values
of two passes for conventional tillage, one for conservation tillage
(used for the BC1060 reduced-tillage category), and zero for no-till.
[EPA 2017 NEI technical support document, section 4.3.3.1 and table 4-24](https://www.epa.gov/sites/default/files/2020-04/documents/nei2017_tsd_full_30apr2020.pdf#page=111).

The analysis uses the USDA gSSURGO silt percentage averaged over cultivated
pixels identified using the USDA 2021 Cropland Data Layer. Within each
tillage category, it weights the county silt terms by BC1060 soybean
harvested acreage to generate one factor per pollutant. The averages use
counties with soil data (over 99.97% of soybean acreage in each tillage
category). FPEAM applies the resulting factors to all of the scenario's
soybean harvested acreage. Each county's soybean tillage emissions reflect
its estimated acreage and tillage mix. The silt input represents cultivated
land generally. The factors estimate tillage dust only. They exclude dust
from soybean planting, harvest, and wind erosion.
[Soil and cropland sources](../softwarex_ammonia/SOURCES.md#soil-ph-and-cropland-mask).

| BC1060 tillage | PM10 (lb/acre) | PM2.5 (lb/acre) |
| --- | ---: | ---: |
| Conventional tillage | 19.28 | 3.86 |
| Reduced tillage | 9.93 | 1.99 |
| No tillage | 0 | 0 |

The same calculation covers barley, cotton, oats, rice, and grain sorghum
using the corresponding rows in EPA's table and separate acreage-weighted
rates by crop and tillage class. The table assigns representative pass
counts to these crops in its no-till category as well. Those counts are
inventory assumptions, and the case has no measurements of individual
field operations. The existing field-dust factors for corn grain, corn
stover, sorghum stubble, and wheat straw still apply.

The remaining unmatched acreage is mostly hay (57.24 million acres)
and wheat (44.75 million acres). The case groups spring and winter wheat,
which have different EPA pass counts. The hay acreage includes established
perennial stands, and the scenario does not identify the acreage tilled
for establishment or renovation that year. Barley and oats straw are
separate products. The grain tillage factors apply once per crop and
provide no estimate for collecting those residues.
[2016 Billion-Ton Report, crop and residue definitions](https://bioenergykdf.ornl.gov/sites/default/files/2020-04/BillionTon_Report_2016_Chapter4.pdf#page=9).

## Equipment crosswalk

| BC1060 equipment | NR08a category | Basis |
| --- | --- | --- |
| Cotton picker and cotton stripper | Diesel other agricultural equipment (2270005055) | An EPA equipment population study lists cotton strippers and pickers under Other Agricultural Equipment. The NONROAD SCC guide and the local EPA model database identify the diesel SCC. |
| Hi-boy | Diesel sprayers (2270005035) | EPA's cotton defoliation assessment identifies the hi-boy as a high-clearance sprayer. The BC1060 cotton maintenance budget specifies diesel. |
| Backhoe | Diesel tractors/loaders/backhoes (2270002066) | EPA's fleet inventory guide gives this SCC for a diesel backhoe. The source budget uses it for rice, while the NONROAD category describes the machine type. |

Sources: [EPA equipment-population classification](https://nepis.epa.gov/Exe/ZyPURL.cgi?Dockey=9100UFPH.txt),
[EPA NONROAD category and SCC guide](https://archive.epa.gov/otaq/models/nonrdmdl/usergd/appendb.pdf),
[EPA cotton defoliation assessment](https://nepis.epa.gov/Exe/ZyPURL.cgi?Dockey=91016QFG.TXT),
and [EPA construction fleet guide](https://nepis.epa.gov/Exe/ZyPURL.cgi?Dockey=P100ISPO.TXT).

Select horsepower bins using the EPA interval convention, open at the lower
bound and closed at the upper bound. A 75 hp backhoe therefore belongs to the
50–75 hp bin. The previous inclusive comparisons could also place it in
75–100 hp. The same correction affects some previously mapped tractors.
[EPA NMIM User Guide, section F8](https://nepis.epa.gov/Exe/ZyPURL.cgi?Dockey=P100K4C7.TXT)
and [EPA MOVES5 training, horsepower categories](https://www.epa.gov/system/files/documents/2025-09/moves5-training-slides-2025-09.pdf#page=688).

The modeled 20-mile combination-truck haul already includes farm-gate wheat
production in Michigan and Wisconsin. The single-axle harvest trucks remain
outside the inventory. The activity budget gives no separate mileage or
endpoints to distinguish those trips from the modeled haul.
The budget does not identify a defensible motorized
source type for the rice-gate or crop-consultant entries. Those activities
remain unassigned.

## Truck payloads

| Feedstocks | Dry short tons per load | Basis |
| --- | ---: | --- |
| Barley, rough rice, grain sorghum | 17.28 | Use the existing BC1060 grain proxy, limited by a 1,000-bushel scenario hopper. The corresponding dry grain volume limits are 20.52, 19.35, and 24.08 short tons at 48, 45, and 56 lb/bu and 14.5%, 14%, and 14% moisture, respectively. |
| Oats | 13.76 | The same 1,000-bushel hopper is volume-limited at 32 lb/bu and 14% moisture. |
| Hay, barley straw, oats straw | 17.28 | Use the existing FPEAM wheat-straw/baled-feedstock value as a large-square-bale transport proxy. For hay, this corresponds to about 19.9 short tons as loaded at 13% moisture. Bale size and packing can change actual loads. |
| Cotton | 3.58 | Express a seed-cotton load in the input table's lint units: four 2,300 kg round modules × 38% lint turnout × 93% dry lint, divided by 907.18474 kg per short ton. Module weight and dry fraction are scenario choices. |

For grain, the [Wilson grain trailer specifications](https://www.wilsontrailer.com/wp-content/uploads/pdfs/brochures/grain/grain-brochure.pdf#page=11)
show tandem-axle hoppers near 1,000 water-level bushels. The
[USDA standard weight and moisture table](https://www.nass.usda.gov/Surveys/Guide_to_NASS_Surveys/Prices/Price_Program_Methodology_v10.pdf#page=139)
and [Iowa State test weights](https://www.extension.iastate.edu/AGDm/wholefarm/pdf/c6-84.pdf)
support the illustrative volume check. For hay, see the [USDA hay dry-matter basis](https://www.nass.usda.gov/Publications/Todays_Reports/reports/cropan25.pdf#page=39)
and [Purdue Extension's description of large-bale hauling](https://ag.purdue.edu/department/extension/ppp/resources/ppp-publications/mobile/ppp-157/secure-your-hay-load-before-you-hit-the-road.html).

The [POLYSYS documentation](https://arec.tennessee.edu/wp-content/uploads/sites/17/2021/03/POLYSYS_documentation_2_main.pdf#page=33)
expresses cotton production in bales. [USDA identifies these as 480 lb lint bales](https://www.ers.usda.gov/topics/crops/cotton-and-wool/cotton-sector-at-a-glance).
The packaged BC1060 cotton production-to-harvested-area ratio is about 750 lb
per acre, consistent with lint. [Delhom et al.](https://www.cotton.org/journal/2023-27/2/upload/JCS27-090.pdf)
report 2,000–2,600 kg for full-size seed-cotton modules and describe loads of
four modules. [University of Florida Extension](https://edis.ifas.ufl.edu/publication/AG450/pdf)
reports typical turnout of 35–40%, with commercial gins near 38%. The
[USDA-ARS moisture guidance](https://www.ars.usda.gov/research/publications/publication/?seqNo115=166310)
supports the selected 7% moisture assumption. The
representative trip uses the same combination-truck scenario as other
feedstocks. It does not specify the actual 2017 mix of module trucks and
flatbeds.

The sensitivity calculation varies only the eight added payloads by ±20%.
It applies both MOVES5 rates and the FPEAM road-dust calculation again.
This range shows the effect of payload assumptions and does not estimate
an uncertainty interval.
