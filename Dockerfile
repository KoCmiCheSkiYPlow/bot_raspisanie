FROM python:3.13-alpine

# Set the working directory
WORKDIR /app

# Install standard font package for alpine
RUN apk add --no-cache ttf-dejavu

# Copy dependencies list and install them
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the bot script
COPY bot.py .

# Run the bot
CMD ["python", "bot.py"]
