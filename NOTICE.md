# Data and licence notice

The website plans over `app/data/boston_places.json`: 38 real Boston landmarks at approximate coordinates, with opening hours, prices and visit lengths written as estimates for this project. The demo's map uses tiles from OpenStreetMap contributors and CARTO, and the built page includes the licence texts of Leaflet (BSD 2-Clause) and the Overpass font (SIL OFL 1.1).

The experiments in `training/` ran on UCSD Google Local reviews and Boston GIS data downloaded for local research. The data source asks for citations of UCTopic (ACL 2022) and Personalized Showcases (SIGIR 2023). This repository does not contain or redistribute that data, and the website does not ship it. The data page does not say that commercial use is allowed, so a model trained on it should not be shipped in a public site without the owners' permission. Check the source terms before reusing it, especially for commercial use.

No credentials, databases or visitor data are included (the optional ALS model file holds place vectors only). Dependency and template licences remain with their owners. No project-wide open-source licence is granted by this notice.
