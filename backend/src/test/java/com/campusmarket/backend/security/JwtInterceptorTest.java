package com.campusmarket.backend.security;

import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.service.JwtService;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class JwtInterceptorTest {

    private final JwtService jwtService = mock(JwtService.class);
    private final JwtInterceptor interceptor = new JwtInterceptor(jwtService);

    @AfterEach
    void clearThreadLocal() {
        CurrentUserContext.clear();
    }

    @Test
    void preHandleSetsCurrentUserAndAfterCompletionRemovesIt() {
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.addHeader("Authorization", "Bearer good.token.value");
        LoginUser loginUser = new LoginUser(8L, "interceptor_test", "USER");
        when(jwtService.parseToken("good.token.value")).thenReturn(loginUser);

        assertTrue(interceptor.preHandle(request, null, null));
        assertSame(loginUser, CurrentUserContext.get());

        interceptor.afterCompletion(request, null, null, null);
        assertNull(CurrentUserContext.get());
    }

    @Test
    void invalidHeaderDoesNotSetThreadLocal() {
        MockHttpServletRequest request = new MockHttpServletRequest();

        assertThrows(BusinessException.class,
                () -> interceptor.preHandle(request, null, null));
        assertNull(CurrentUserContext.get());
        verifyNoInteractions(jwtService);
    }

    @Test
    void invalidTokenDoesNotSetThreadLocal() {
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.addHeader("Authorization", "Bearer bad.token.value");
        when(jwtService.parseToken("bad.token.value"))
                .thenThrow(new BusinessException(ErrorCode.UNAUTHORIZED));

        assertThrows(BusinessException.class,
                () -> interceptor.preHandle(request, null, null));
        assertNull(CurrentUserContext.get());
    }
}
