#include "McpServer.h"
#include "mcp_access.h"
#include <ArduinoJson.h>
#include <WiFi.h>
#include <esp_http_server.h>
#include <memory>
#include <new>

namespace McpServer {
namespace {
constexpr size_t MAX_BODY = 2048;
constexpr char PROTOCOL[] = "2025-11-25";
httpd_handle_t server = nullptr;
Reader readTool = nullptr;
const char *version = nullptr;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
uint32_t requests = 0, rejected = 0, calls = 0;
struct Tool { const char *name; const char *description; };
constexpr Tool TOOLS[] = {
  {"get_sensor_readings", "Consulta lecturas reales actuales del DHT11 y MPU-6050, unidades, antiguedad y validez."},
  {"get_model_predictions", "Consulta predicciones locales de ambiente, movimiento e imagen; confianza no equivale a exactitud."},
  {"get_device_status", "Consulta firmware, arranque, Wi-Fi, salud del muestreo y transporte AWS, sin credenciales."},
  {"get_alarm_state", "Consulta alarmas confirmadas por modelos, episodios y validez; no determina seguridad medica."}
};
bool supported(const char *v) {
  return v && (!strcmp(v,PROTOCOL) || !strcmp(v,"2025-06-18") || !strcmp(v,"2025-03-26"));
}
bool header(httpd_req_t *req, const char *name, char *out, size_t size) {
  const size_t length = httpd_req_get_hdr_value_len(req,name);
  return length && length < size && httpd_req_get_hdr_value_str(req,name,out,size) == ESP_OK;
}
esp_err_t send(httpd_req_t *req, const char *status, const char *body) {
  httpd_resp_set_status(req,status);
  httpd_resp_set_type(req,"application/json");
  httpd_resp_set_hdr(req,"Cache-Control","no-store");
  httpd_resp_set_hdr(req,"X-Content-Type-Options","nosniff");
  // Bounded one-request connections avoid idle clients holding the MCU's sockets.
  httpd_resp_set_hdr(req,"Connection","close");
  return httpd_resp_send(req,body,HTTPD_RESP_USE_STRLEN);
}
esp_err_t reject(httpd_req_t *req, const char *status, const char *message) {
  portENTER_CRITICAL(&mux); ++rejected; portEXIT_CRITICAL(&mux);
  return send(req,status,message);
}
esp_err_t rpcError(httpd_req_t *req, JsonVariantConst id, int code, const char *message,
                   const char *status = "200 OK") {
  JsonDocument doc;
  doc["jsonrpc"] = "2.0";
  doc["id"] = id;
  doc["error"]["code"] = code;
  doc["error"]["message"] = message;
  String body;
  serializeJson(doc,body);
  return send(req,status,body.c_str());
}
esp_err_t handle(httpd_req_t *req) {
  portENTER_CRITICAL(&mux); ++requests; portEXIT_CRITICAL(&mux);
  char value[256];
  if (httpd_req_get_hdr_value_len(req,"Origin")) {
    const String own = "http://"+WiFi.localIP().toString()+":8080";
    if (!header(req,"Origin",value,sizeof(value)) || own != value)
      return reject(req,"403 Forbidden","{\"error\":\"origin_not_allowed\"}");
  }
  bool authorized = header(req,"Authorization",value,sizeof(value));
  const String expected = String("Bearer ")+MCP_TOKEN;
  if (authorized) {
    authorized = strlen(value) == expected.length();
    volatile uint8_t different = 0;
    if (authorized) {
      for (size_t i=0;i<expected.length();++i) different = different | uint8_t(value[i]^expected[i]);
      authorized = different == 0;
    }
  }
  if (!authorized) return reject(req,"401 Unauthorized","{\"error\":\"unauthorized\"}");
  if (req->method != HTTP_POST) {
    httpd_resp_set_hdr(req,"Allow","POST");
    return send(req,"405 Method Not Allowed","{\"error\":\"no_stream_or_session\"}");
  }
  if (httpd_req_get_hdr_value_len(req,"MCP-Protocol-Version") &&
      (!header(req,"MCP-Protocol-Version",value,sizeof(value)) || !supported(value)))
    return reject(req,"400 Bad Request","{\"error\":\"unsupported_protocol\"}");
  if (!header(req,"Content-Type",value,sizeof(value)) ||
      (strcmp(value,"application/json") && strncmp(value,"application/json;",17)))
    return reject(req,"415 Unsupported Media Type","{\"error\":\"json_required\"}");
  if (!header(req,"Accept",value,sizeof(value)) || !strstr(value,"application/json") || !strstr(value,"text/event-stream"))
    return reject(req,"406 Not Acceptable","{\"error\":\"accept_json_and_sse\"}");
  if (!req->content_len || req->content_len > MAX_BODY)
    return reject(req,"413 Content Too Large","{\"error\":\"body_limit_2048\"}");
  std::unique_ptr<char[]> body(new(std::nothrow) char[req->content_len+1]);
  if (!body) return reject(req,"503 Service Unavailable","{\"error\":\"memory_busy\"}");
  size_t received = 0;
  while (received < req->content_len) {
    const int count = httpd_req_recv(req,body.get()+received,req->content_len-received);
    if (count <= 0) return reject(req,"408 Request Timeout","{\"error\":\"incomplete_body\"}");
    received += count;
  }
  body[received] = 0;
  JsonDocument request, response;
  if (deserializeJson(request,body.get(),received,DeserializationOption::NestingLimit(12)))
    return rpcError(req,JsonVariantConst(),-32700,"Parse error","400 Bad Request");
  const auto id = request["id"].as<JsonVariantConst>();
  const char *method = request["method"] | "";
  if (!request.is<JsonObject>() || request["jsonrpc"] != "2.0" || !*method ||
      (!id.isNull() && !id.is<const char *>() && !id.is<int64_t>()))
    return rpcError(req,JsonVariantConst(),-32600,"Invalid Request","400 Bad Request");
  if (id.isNull()) {
    // No server-to-client requests are issued; accept only supported notifications.
    if (!strcmp(method,"notifications/initialized") || !strcmp(method,"notifications/cancelled"))
      return send(req,"202 Accepted","");
    return reject(req,"400 Bad Request","{\"error\":\"unsupported_notification\"}");
  }
  response["jsonrpc"] = "2.0";
  response["id"] = id;
  JsonObject result = response["result"].to<JsonObject>();
  if (!strcmp(method,"initialize")) {
    const char *requested = request["params"]["protocolVersion"] | "";
    if (!*requested || !request["params"]["clientInfo"].is<JsonObject>() || !request["params"]["capabilities"].is<JsonObject>())
      return rpcError(req,id,-32602,"Invalid initialization parameters");
    result["protocolVersion"] = supported(requested) ? requested : PROTOCOL;
    result["capabilities"]["tools"]["listChanged"] = false;
    result["serverInfo"]["name"] = "ruta-salud-esp32s3";
    result["serverInfo"]["version"] = version;
    result["instructions"] = "Lecturas fisicas en la ESP32-S3. Comprobar validez y antiguedad. Las predicciones y alarmas son una demostracion, no diagnostico medico.";
  } else if (!strcmp(method,"ping")) {
    // Empty object result.
  } else if (!strcmp(method,"tools/list")) {
    JsonArray list = result["tools"].to<JsonArray>();
    for (const auto &item : TOOLS) {
      JsonObject tool = list.add<JsonObject>();
      tool["name"] = item.name;
      tool["description"] = item.description;
      tool["inputSchema"]["type"] = "object";
      tool["inputSchema"]["properties"].to<JsonObject>();
      tool["inputSchema"]["additionalProperties"] = false;
      tool["annotations"]["readOnlyHint"] = true;
      tool["annotations"]["destructiveHint"] = false;
      tool["annotations"]["idempotentHint"] = true;
      tool["annotations"]["openWorldHint"] = false;
    }
  } else if (!strcmp(method,"tools/call")) {
    const char *name = request["params"]["name"] | "";
    bool found = false;
    for (const auto &tool : TOOLS) found |= !strcmp(name,tool.name);
    if (!found) return rpcError(req,id,-32602,"Unknown tool");
    JsonVariantConst args = request["params"]["arguments"];
    if ((!args.isNull() && !args.is<JsonObjectConst>()) || args.size())
      return rpcError(req,id,-32602,"Tool accepts an empty arguments object");
    const String reading = readTool(name);
    JsonDocument data;
    if (!reading.length() || deserializeJson(data,reading) || !data.is<JsonObject>())
      return rpcError(req,id,-32603,"Reading unavailable");
    JsonObject text = result["content"].to<JsonArray>().add<JsonObject>();
    text["type"] = "text";
    text["text"] = reading;
    result["structuredContent"] = data.as<JsonObject>();
    result["isError"] = false;
    portENTER_CRITICAL(&mux); ++calls; portEXIT_CRITICAL(&mux);
  } else return rpcError(req,id,-32601,"Method not found");
  String output;
  serializeJson(response,output);
  return send(req,"200 OK",output.c_str());
}
}
bool begin(Reader reader, const char *firmware) {
  if (server) return true;
  readTool = reader;
  version = firmware;
  if (!reader) return false;
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  config.server_port = 8080;
  config.core_id = 1;
  config.task_priority = 1;
  config.stack_size = 12288;
  config.max_open_sockets = 2;
  config.max_uri_handlers = 3;
  config.max_req_hdr_len = 1024;
  config.recv_wait_timeout = 2;
  config.send_wait_timeout = 2;
  config.lru_purge_enable = true;
  if (httpd_start(&server,&config) != ESP_OK) { server = nullptr; return false; }
  for (httpd_method_t method : {HTTP_POST,HTTP_GET,HTTP_DELETE}) {
    httpd_uri_t route = {};
    route.uri = "/mcp";
    route.method = method;
    route.handler = handle;
    if (httpd_register_uri_handler(server,&route) != ESP_OK) {
      httpd_stop(server); server = nullptr; return false;
    }
  }
  return true;
}
String statusJson() {
  portENTER_CRITICAL(&mux);
  const uint32_t count = requests, denied = rejected, tools = calls;
  portEXIT_CRITICAL(&mux);
  char out[256];
  snprintf(out,sizeof(out),"{\"ready\":%s,\"port\":8080,\"protocol\":\"%s\",\"requests\":%lu,\"rejected\":%lu,\"tool_calls\":%lu}",
    server?"true":"false",PROTOCOL,(unsigned long)count,(unsigned long)denied,(unsigned long)tools);
  return String(out);
}
}
