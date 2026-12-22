package vn.edu.sales.api;

import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.RequestBuilder;
import vn.edu.sales.support.MemberAApiTestSupport;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;

/** OBS-01: every response carries a lookup id, repeated in error bodies and in the backend log lines. */
@ExtendWith(OutputCaptureExtension.class)
class RequestIdApiTest extends MemberAApiTestSupport {
    private static final String HEADER = "X-Request-Id";
    private static final String GENERATED = "[0-9a-f]{32}";

    @Test
    @DisplayName("AC-10: a successful response carries a generated X-Request-Id")
    void successfulResponseCarriesAnId() throws Exception {
        MvcResult result = mvc.perform(get("/api/products")).andReturn();

        assertThat(result.getResponse().getStatus()).isEqualTo(200);
        assertThat(result.getResponse().getHeader(HEADER)).matches(GENERATED);
    }

    @Test
    @DisplayName("AC-10: 400, 401, 403, 404 and 409 bodies repeat the X-Request-Id header in requestId")
    void errorBodiesRepeatTheHeader() throws Exception {
        String customer = registerCustomer();
        Map<Integer, RequestBuilder> requests = Map.of(
                400, post("/api/auth/register").contentType(MediaType.APPLICATION_JSON).content("{}"),
                401, get("/api/users/me"),
                403, get("/api/admin/orders").header("Authorization", "Bearer " + customer),
                404, get("/api/products/{id}", 999_999),
                409, post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                        .content(body(Map.of("fullName", "Twice", "email", EMAIL, "password", ORIGINAL))));

        for (var entry : requests.entrySet()) {
            MvcResult result = mvc.perform(entry.getValue()).andReturn();
            String header = result.getResponse().getHeader(HEADER);
            JsonNode error = payload(result);
            assertThat(result.getResponse().getStatus()).as("status").isEqualTo(entry.getKey());
            assertThat(header).as("header of %s", entry.getKey()).matches(GENERATED);
            assertThat(error.path("requestId").asText()).as("body of %s", entry.getKey()).isEqualTo(header);
        }
    }

    @Test
    @DisplayName("AC-12: a well formed client id (direct call, no Nginx) is kept in the header and the body")
    void wellFormedClientIdIsKept() throws Exception {
        MvcResult result = mvc.perform(get("/api/products/{id}", 999_999).header(HEADER, "client-Trace_01"))
                .andReturn();

        assertThat(result.getResponse().getHeader(HEADER)).isEqualTo("client-Trace_01");
        assertThat(payload(result).path("requestId").asText()).isEqualTo("client-Trace_01");
    }

    @Test
    @DisplayName("AC-12: a malformed client id is replaced and never reaches the log")
    void malformedClientIdIsReplacedAndNeverLogged(CapturedOutput output) throws Exception {
        String tooLong = "x".repeat(65);
        for (String malformed : List.of("bad id", tooLong, "evil\nINJECTED-LINE", "")) {
            MvcResult result = mvc.perform(get("/api/products/{id}", 999_999).header(HEADER, malformed))
                    .andReturn();
            String header = result.getResponse().getHeader(HEADER);

            assertThat(header).as("replacement for [%s]", malformed).matches(GENERATED);
            assertThat(payload(result).path("requestId").asText()).isEqualTo(header);
            assertThat(output.getOut()).contains(header);
        }
        assertThat(output.getOut()).doesNotContain("INJECTED-LINE").doesNotContain(tooLong).doesNotContain("bad id");
    }

    @Test
    @DisplayName("AC-11: the error line of a request names the backend and carries the request id")
    void errorLineCarriesBackendAndId(CapturedOutput output) throws Exception {
        MvcResult result = mvc.perform(get("/api/products/{id}", 999_999)).andReturn();
        String id = result.getResponse().getHeader(HEADER);

        assertThat(output.getOut().lines()
                .filter(line -> line.contains("[local," + id + "]"))
                .filter(line -> line.contains("status=404 code=RESOURCE_NOT_FOUND method=GET path=/api/products/999999")))
                .hasSize(1);
    }
}
