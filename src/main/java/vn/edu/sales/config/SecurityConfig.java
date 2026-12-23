package vn.edu.sales.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.actuate.autoconfigure.security.servlet.EndpointRequest;
import org.springframework.boot.actuate.autoconfigure.web.server.ManagementPortType;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpMethod;
import org.springframework.security.config.Customizer;
import org.springframework.security.config.annotation.method.configuration.EnableMethodSecurity;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import vn.edu.sales.api.system.common.ApiError;
import vn.edu.sales.api.system.common.ApiErrorRecorder;
import vn.edu.sales.infrastructure.security.AuthRateLimitFilter;
import vn.edu.sales.infrastructure.security.HumanCheckFilter;
import vn.edu.sales.infrastructure.security.JwtAuthenticationFilter;

@Configuration
@EnableMethodSecurity
public class SecurityConfig {
    @Bean
    PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder();
    }

    @Bean
    SecurityFilterChain securityFilterChain(
            HttpSecurity http,
            JwtAuthenticationFilter jwtFilter,
            AuthRateLimitFilter authRateLimitFilter,
            HumanCheckFilter humanCheckFilter,
            ObjectMapper objectMapper,
            ApiErrorRecorder errors,
            @Value("${app.security.expose-dev-tools:true}") boolean exposeDevTools,
            Environment environment
    ) throws Exception {
        // Health and metrics are open to whoever reaches them, so they are opened only on a management port of
        // their own (never routed by Nginx) or on a dev machine. Otherwise they need a login like any other path.
        boolean openMonitoring = exposeDevTools
                || ManagementPortType.get(environment) == ManagementPortType.DIFFERENT;
        return http
                .csrf(csrf -> csrf.disable())
                .cors(Customizer.withDefaults())
                .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .headers(headers -> headers.frameOptions(frame -> {
                    if (exposeDevTools) {
                        frame.sameOrigin();
                    } else {
                        frame.deny();
                    }
                }))
                .exceptionHandling(exceptions -> exceptions
                        .authenticationEntryPoint((request, response, exception) -> {
                            response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
                            response.setContentType("application/json;charset=UTF-8");
                            objectMapper.writeValue(response.getWriter(), errors.record(request, ApiError.of(
                                    HttpServletResponse.SC_UNAUTHORIZED, "UNAUTHORIZED",
                                    "Yêu cầu đăng nhập", request.getRequestURI())));
                        })
                        .accessDeniedHandler((request, response, exception) -> {
                            response.setStatus(HttpServletResponse.SC_FORBIDDEN);
                            response.setContentType("application/json;charset=UTF-8");
                            objectMapper.writeValue(response.getWriter(), errors.record(request, ApiError.of(
                                    HttpServletResponse.SC_FORBIDDEN, "FORBIDDEN",
                                    "Không đủ quyền truy cập", request.getRequestURI())));
                        }))
                .authorizeHttpRequests(auth -> {
                    auth.requestMatchers("/api/auth/register", "/api/auth/login", "/error", "/api/health").permitAll();
                    auth.requestMatchers("/api/auth/logout", "/api/auth/logout-all").authenticated();
                    if (exposeDevTools) {
                        auth.requestMatchers("/swagger-ui/**", "/swagger-ui.html", "/v3/api-docs/**", "/h2-console/**").permitAll();
                    }
                    if (openMonitoring) {
                        auth.requestMatchers(EndpointRequest.to("health", "prometheus")).permitAll();
                    }
                    auth.requestMatchers(HttpMethod.GET, "/api/products/**", "/api/flash-sales").permitAll();
                    auth.requestMatchers("/api/cart/**", "/api/cart").hasRole("CUSTOMER");
                    auth.requestMatchers("/api/orders/**").hasRole("CUSTOMER");
                    auth.requestMatchers("/api/products/**", "/api/admin/**").hasRole("ADMIN");
                    auth.anyRequest().authenticated();
                })
                .addFilterBefore(jwtFilter, UsernamePasswordAuthenticationFilter.class)
                .addFilterBefore(humanCheckFilter, JwtAuthenticationFilter.class)
                .addFilterBefore(authRateLimitFilter, HumanCheckFilter.class)
                .build();
    }
}
