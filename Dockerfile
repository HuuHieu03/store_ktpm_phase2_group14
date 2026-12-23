FROM maven:3.9.11-eclipse-temurin-21 AS build
WORKDIR /workspace
COPY pom.xml .
COPY src src
# The cache keeps downloaded libraries between builds, so a code change does not fetch them all again.
RUN --mount=type=cache,target=/root/.m2 mvn -B clean package -DskipTests

FROM eclipse-temurin:21-jre-alpine
RUN apk add --no-cache curl && adduser -S -H app
WORKDIR /app
COPY --from=build /workspace/target/single-store-service-0.0.1-SNAPSHOT.jar app.jar
# The process can read the jar but not change it.
USER app
EXPOSE 8080
# Heap as a share of the container's memory limit (compose.yaml); the rest is for threads, metaspace and buffers.
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=60", "-jar", "/app/app.jar"]
