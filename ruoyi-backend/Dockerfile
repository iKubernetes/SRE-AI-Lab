FROM maven:3.9-eclipse-temurin-8 AS build
WORKDIR /build
COPY . .
RUN mvn -B -DskipTests -pl ruoyi-admin -am package
FROM eclipse-temurin:8-jre
COPY --from=build /build/ruoyi-admin/target/ruoyi-admin.jar /app.jar
ENTRYPOINT ["java","-jar","/app.jar"]
