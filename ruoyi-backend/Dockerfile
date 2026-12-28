FROM maven:3.9-eclipse-temurin-8 AS build
WORKDIR /build
COPY . .
RUN mvn -B -DskipTests -pl ruoyi-admin -am package
FROM eclipse-temurin:8-jre
ADD https://repo.maven.apache.org/maven2/io/opentelemetry/javaagent/opentelemetry-javaagent/2.14.0/opentelemetry-javaagent-2.14.0.jar /otel.jar
RUN echo "16f8e28fa1ddcd56ed85bf633bd1d1fbc78ea7c4cc50e8c5726b2a319f5058c8  /otel.jar" | sha256sum -c -
COPY --from=build /build/ruoyi-admin/target/ruoyi-admin.jar /app.jar
ENTRYPOINT ["java","-jar","/app.jar"]
