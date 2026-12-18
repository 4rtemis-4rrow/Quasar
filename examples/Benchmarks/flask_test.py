from flask import Flask, Response

app = Flask(__name__)


@app.route("/health", methods=["GET"])
def no_content():
    return Response(status=204)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
