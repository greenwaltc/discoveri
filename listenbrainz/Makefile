clone-listenbrainz-server:
	git clone https://github.com/metabrainz/listenbrainz-server.git

cold-start:
	cd listenbrainz-server && \
	./develop.sh build && \
	./develop.sh up	&& \
	./develop.sh manage init_db --create-db && \
	./develop.sh manage init_ts_db --create-db && \
	./develop.sh spark build && \
	./develop.sh spark format && \
	./develop.sh spark up


spark-run-job:
	cd listenbrainz-server && \
	./develop.sh spark run spark_reader python manage.py spark