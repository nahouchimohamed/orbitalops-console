package server

import (
	"io"
	"log/slog"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"

	"google.golang.org/grpc"
)

func TestNewGatewayWithFakeOrbit(t *testing.T) {
	lis, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	gs := grpc.NewServer()
	go gs.Serve(lis)
	defer gs.Stop()

	logger := slog.New(slog.NewTextHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelError}))
	h, cleanup, err := New(Config{
		HTTPAddr:    ":0",
		PlanningURL: "http://127.0.0.1:9",
		OrbitGRPC:   lis.Addr().String(),
		CORSOrigins: []string{"http://localhost:5173"},
	}, logger)
	if err != nil {
		t.Fatal(err)
	}
	defer cleanup()
	if h == nil {
		t.Fatal("expected handler")
	}
}

func backend(t *testing.T, name string) *httptest.Server {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, name+" "+r.URL.Path)
	}))
	t.Cleanup(srv.Close)
	return srv
}

func gateway(t *testing.T, planningURL, visionURL string) http.Handler {
	t.Helper()
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	h, cleanup, err := New(Config{
		PlanningURL: planningURL,
		VisionURL:   visionURL,
		OrbitGRPC:   "127.0.0.1:9",
	}, logger)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(cleanup)
	return h
}

func TestRoutesReachTheRightService(t *testing.T) {
	h := gateway(t, backend(t, "planning").URL, backend(t, "vision").URL)
	for path, want := range map[string]string{
		"/api/v1/analyses":                        "vision",
		"/api/v1/analyses/1/scenes/2/preview.jpg": "vision",
		"/api/v1/water-model":                     "vision",
		"/api/v1/plans":                           "planning",
		"/api/v1/satellites":                      "planning",
	} {
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, path, nil))
		if got := rec.Body.String(); got != want+" "+path {
			t.Errorf("%s answered %q, want it from %s", path, got, want)
		}
	}
}

func TestVisionOutageIsReportedAsBadGateway(t *testing.T) {
	h := gateway(t, backend(t, "planning").URL, "http://127.0.0.1:9")
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/analyses", nil))
	if rec.Code != http.StatusBadGateway || !strings.Contains(rec.Body.String(), "unavailable") {
		t.Fatalf("got %d %s", rec.Code, rec.Body.String())
	}
}
