1. Set up an API with artists as input and undiscovered artists as output.
    1. Get ListenBrainz server running locally
    1. Get ListenBrainz spark jobs running locally
    1. Download full data dump of ListenBrainz database
    1. Process ListenBrainz data dumps through spark jobs locally to produce a local graph database of scrobbles.
1. Develop a mobile UI front end that accesses that single API endpoint.