#include <memory>
#include <string>
#include <thread>
#include <chrono>
#include <atomic>
#include <cstdlib>
#include <cstdint>
#include <cstdio>
#include <unistd.h>
#include <sys/stat.h>
#include <vector>

#define DISCORDPP_IMPLEMENTATION
#include "discordpp.h"

static std::shared_ptr<discordpp::Client> client;
static std::thread callback_thread;
static std::atomic<bool> running{false};
static std::atomic<bool> sdk_ready{false};

static bool configure_discord_ipc()
{
#ifdef __linux__
    const char* configured_runtime = std::getenv("XDG_RUNTIME_DIR");
    std::vector<std::string> runtime_dirs;

    if (configured_runtime && configured_runtime[0])
        runtime_dirs.emplace_back(configured_runtime);

    char uid_runtime[64];
    std::snprintf(uid_runtime, sizeof(uid_runtime),
                  "/run/user/%u", static_cast<unsigned int>(getuid()));
    runtime_dirs.emplace_back(uid_runtime);
    runtime_dirs.emplace_back(std::string(uid_runtime) + "/snap.discord");

    for (const std::string& runtime_dir : runtime_dirs)
    {
        struct stat socket_stat {};
        const std::string socket_path = runtime_dir + "/discord-ipc-0";
        if (stat(socket_path.c_str(), &socket_stat) == 0)
        {
            setenv("XDG_RUNTIME_DIR", runtime_dir.c_str(), 1);
            return true;
        }
    }
    return false;
#else
    return true;
#endif
}

extern "C" {

bool discord_start(uint64_t application_id)
{
    if (running)
        return true;

    if (!configure_discord_ipc())
        return false;

    client = std::make_shared<discordpp::Client>();
    if (application_id == 0)
        application_id = 1576730250266546318;
    client->SetApplicationId(application_id);

    running = true;
    sdk_ready = true;

    callback_thread = std::thread([]()
    {
        while (running)
        {
            discordpp::RunCallbacks();
            std::this_thread::sleep_for(
                std::chrono::milliseconds(100));
        }
    });

    return true;
}

bool discord_update(
    const char* name,
    const char* description,
    const char* image_url,
    uint64_t start_time)
{
    if (!running || !client || !sdk_ready)
        return false;

    discordpp::Activity activity;

    activity.SetType(discordpp::ActivityTypes::Playing);
    activity.SetName("CustomPresence");
    activity.SetDetails(name ? name : "CustomPresence");
    std::string state = (description && description[0]) ? description : "CustomPresence";
    if (state.size() < 2)
        state = "CustomPresence";
    activity.SetState(state);
    activity.SetStatusDisplayType(discordpp::StatusDisplayTypes::Name);

    if (start_time > 0)
    {
        discordpp::ActivityTimestamps timestamps;
        timestamps.SetStart(start_time);
        activity.SetTimestamps(timestamps);
    }

    if (image_url && image_url[0] != '\0')
    {
        discordpp::ActivityAssets assets;
        assets.SetLargeImage(image_url);
        assets.SetLargeText("CustomPresence");
        activity.SetAssets(assets);
    }

    std::atomic<int> update_result{-1};
    client->UpdateRichPresence(
        activity,
        [&update_result](discordpp::ClientResult result)
        {
            if (!result.Successful())
                std::fprintf(stderr, "Discord Rich Presence error: %s\n",
                             result.ToString().c_str());
            update_result = result.Successful() ? 1 : 0;
        });

    for (int i = 0; i < 100 && update_result.load() == -1; ++i)
    {
        std::this_thread::sleep_for(
            std::chrono::milliseconds(100));
    }

    return update_result.load() == 1;
}

void discord_clear()
{
    if (running && client)
        client->ClearRichPresence();
}

void discord_stop()
{
    if (!running)
        return;

    running = false;

    if (callback_thread.joinable())
        callback_thread.join();

    if (client)
    {
        client->ClearRichPresence();
        client->Disconnect();
    }

    sdk_ready = false;
    client.reset();
}

}