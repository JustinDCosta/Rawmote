# The app for the phone
FROM node:24-slim AS web
WORKDIR /src
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web .
RUN npm run build

# The Windows service. .NET Framework programs can be compiled on Linux.
FROM mcr.microsoft.com/dotnet/sdk:10.0 AS agent
WORKDIR /src
COPY laptop/agent/RawmoteAgent.csproj .
RUN dotnet restore
COPY laptop/agent .
RUN dotnet build --no-restore -c Release -o /out

# The part of the Windows sign-in screen that takes the fingerprint
FROM debian:trixie-slim AS unlock
RUN apt-get update \
    && apt-get install -y --no-install-recommends g++-mingw-w64-x86-64-win32 make \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY laptop/unlock .
RUN make OUT=/out

# The widget for Android phones
FROM debian:trixie-slim AS widget
RUN apt-get update \
    && apt-get install -y --no-install-recommends aapt openjdk-21-jdk-headless unzip zip zipalign \
    && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:16fdb74c55e59ae3ef52def135aec713508467bd56d7dabcd8c9be31fa8b20f3 \
    https://dl.google.com/android/repository/platform-34-ext7_r03.zip /tools/platform.zip
ADD --checksum=sha256:1b6a1ae2e088c7821256c71e1e5df7b0d0b1e4ed397bede779bfe116754895ac \
    https://dl.google.com/dl/android/maven2/com/android/tools/r8/9.6.3/r8-9.6.3.jar /tools/r8.jar
RUN unzip -jq /tools/platform.zip '*/android.jar' -d /tools
WORKDIR /src
COPY widget .
COPY web/public/icon-maskable.png res/drawable-nodpi/icon_image.png
RUN ./build.sh /tools/android.jar /tools/r8.jar /rawmote.apk

FROM python:3.13-slim
# Reads the text on screenshots for models that cannot see pictures
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server/requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY server/rawmote rawmote
COPY --from=web /src/dist web
COPY --from=agent /out/RawmoteAgent.exe laptop/
COPY --from=unlock /out/RawmoteUnlock.dll laptop/
COPY laptop/install.ps1 laptop/uninstall.ps1 laptop/
COPY --from=widget /rawmote.apk widget/
RUN install -d -o 1000 -g 1000 /data
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp \
    RAWMOTE_DATA=/data RAWMOTE_WEB=/app/web RAWMOTE_LAPTOP=/app/laptop RAWMOTE_WIDGET=/app/widget/rawmote.apk
USER 1000:1000
VOLUME /data
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD ["python", "-c", "import os, urllib.request as r; r.urlopen('http://' + os.environ.get('RAWMOTE_WEB_BIND', '127.0.0.1:8420') + '/api/health', timeout=4)"]
ENTRYPOINT ["python", "-m", "rawmote"]
