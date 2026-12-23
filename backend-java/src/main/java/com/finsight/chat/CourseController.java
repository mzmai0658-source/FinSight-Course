package com.finsight.chat;

import com.fasterxml.jackson.databind.JsonNode;
import com.finsight.common.api.ApiResponse;
import com.finsight.common.api.ErrorCode;
import com.finsight.common.exception.BizException;
import com.finsight.common.security.SecurityUtils;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.reactive.function.client.WebClient;
import org.springframework.web.reactive.function.client.WebClientResponseException;

@RestController
@RequestMapping("/api")
public class CourseController {
    private final WebClient agent;
    private static final String ROOT="/internal/course/";
    public CourseController(@Qualifier("agentWebClient") WebClient agent) { this.agent=agent; }
    private static void admin() {
        if (!SecurityUtils.currentUser().isAdmin()) throw new BizException(ErrorCode.FORBIDDEN);
    }
    private static String path(String id) {
        if (!id.matches("[a-zA-Z0-9_-]{1,64}")) throw new BizException(ErrorCode.BAD_REQUEST);
        return "experiments/"+id;
    }
    private ApiResponse<JsonNode> call(String path, JsonNode body) {
        var req=body==null ? agent.get().uri(ROOT+path) :
            agent.post().uri(ROOT+path).contentType(MediaType.APPLICATION_JSON).bodyValue(body);
        try {
            return ApiResponse.ok(req.retrieve().bodyToMono(JsonNode.class).block(Duration.ofSeconds(75)));
        } catch (WebClientResponseException ex) {
            throw new BizException(switch(ex.getStatusCode().value()) {
                case 404 -> ErrorCode.NOT_FOUND;
                case 409 -> ErrorCode.CONFLICT;
                default -> ErrorCode.BAD_REQUEST;
            });
        }
    }
    @GetMapping("/experiments")
    ApiResponse<JsonNode> list(){return call("experiments",null);}
    @PostMapping("/experiments")
    ApiResponse<JsonNode> create(@RequestBody JsonNode body){admin();return call("experiments",body);}
    @GetMapping("/experiments/compare")
    ApiResponse<JsonNode> compareRuns(@RequestParam String left, @RequestParam String right,
                                     @RequestParam(defaultValue = "true") boolean rescored) {
        path(left);
        path(right);
        return call("experiments/compare?left="+left+"&right="+right+"&rescored="+rescored,null);
    }
    @GetMapping("/experiments/{id}")
    ApiResponse<JsonNode> status(@PathVariable String id){return call(path(id),null);}
    @GetMapping("/experiments/{id}/results")
    ApiResponse<JsonNode> results(@PathVariable String id, @RequestParam(defaultValue = "false") boolean rescored){return call(path(id)+"/results?rescored="+rescored,null);}
    @PostMapping("/experiments/{id}/cancel")
    ApiResponse<JsonNode> cancel(@PathVariable String id){admin();return call(path(id)+"/cancel",com.fasterxml.jackson.databind.node.JsonNodeFactory.instance.objectNode());}
    @GetMapping("/experiments/{id}/export")
    ResponseEntity<byte[]> export(@PathVariable String id, @RequestParam(defaultValue = "false") boolean rescored){
        byte[] csv=agent.get().uri(ROOT+path(id)+"/export?rescored="+rescored).retrieve().bodyToMono(byte[].class).block(Duration.ofSeconds(30));
        return ResponseEntity.ok().header(HttpHeaders.CONTENT_DISPOSITION,"attachment; filename="+id+".csv")
            .contentType(MediaType.parseMediaType("text/csv;charset=utf-8")).body(csv);
    }
    @GetMapping("/models/status")
    ApiResponse<JsonNode> models(){return call("models/status",null);}
    @PostMapping("/datasets/select")
    ApiResponse<JsonNode> selectDataset(@RequestBody JsonNode body){admin();return call("datasets/select",body);}
    @GetMapping("/datasets")
    ApiResponse<JsonNode> datasets(){return call("datasets",null);}
    @PostMapping("/retrieval/compare")
    ApiResponse<JsonNode> compare(@RequestBody JsonNode body){admin();return call("retrieval/compare",body);}
}
