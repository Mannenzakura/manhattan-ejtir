# M21 scheduled service and access

This public-source extension models route M21 with the shapes in service on Wednesday 9 October 2024. The MTA schedule gives times and sequence numbers at major stops, and its companion route/stop table covers ordinary calls. Direction-specific stops project onto each dated shape within 30 m. All published sequence numbers, including both endpoints, agree with the resulting order. The excluded westbound variant stop lies 301 m off that day's shape. The archived published data yield 21 eastbound and 19 westbound stops.

For each complete trip, interpolate ordinary stop times between published timepoints in proportion to distance along the shape. These derived stop times represent schedules. Uniform arrivals between 08:00 and 09:00 receive the time-weighted wait until the next call, including the first call after the hour. Segment runtime uses the median scheduled journey time among departures during the hour. This is a static AM assignment with scheduled service and unobserved passenger transfer times.

Pedestrians enter the full modeled M21 route within 400 m along the directed-independent LION pedestrian network. The search includes both projection legs and off-network offsets. The subway catchment remains 800 m. Bus-to-subway transfers require a signed entrance within 250 m of pedestrian-network travel, with entry and exit flags checked separately and a horizontal proxy from entrance to the corresponding subway station coordinate. For the existing M21 service we represent the complete direction-specific route. Other surface routes have not yet been added.

To regenerate the compact parameters, copy this directory to a scratch directory. Use the kit Python environment with numpy, pandas, pyproj, shapely and scipy. Run the following commands from the scratch copy, supplying the actual path of the extracted Manhattan release.

```
python acquire_bus.py
python fetch_entrance.py
python derive_bus.py --city PATH_TO_MANHATTAN --entrances entrances.csv
```

Compare the resulting m21_controls.json with pipeline/params/modal_inputs/m21_controls.json. Raw queries, dated bundle and row filters, truncation counts and repeat-response SHA-256 receipts are included in the acquisition scripts or evidence/receipts. The New York State distributor and MTA public archives provide the service evidence. Their common MTA origin supplies no second independent planning layer.
