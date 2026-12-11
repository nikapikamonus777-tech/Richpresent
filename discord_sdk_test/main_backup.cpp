#include <iostream>
#include <memory>
#include <thread>
#include <chrono>
#include <cstdint>

#define DISCORDPP_IMPLEMENTATION
#include "discordpp.h"

int main()
{
    std::cout << "Starting CustomPresence SDK test...\n";

    auto client = std::make_shared<discordpp::Client>();
    client->SetApplicationId(1576730250266546318);

    discordpp::Activity activity;

    activity.SetType(discordpp::ActivityTypes::Playing);
    activity.SetName("GTA VI");
    activity.SetDetails("Testing CustomPresence");
    activity.SetState("Playing");

    discordpp::ActivityAssets assets;

    assets.SetLargeImage("https://i.ibb.co/jPp5Z3GL/image.jpg");
    assets.SetLargeText("CustomPresence");

activity.SetAssets(assets);

    std::cout << "Sending Rich Presence without Connect...\n";

    client->UpdateRichPresence(
        activity,
        [](discordpp::ClientResult result)
        {
            if (result.Successful())
                std::cout << "[SUCCESS] Presence updated!\n";
            else
                std::cout << "[ERROR] " << result.ToString() << "\n";
        }
    );

    for (int i = 0; i < 100; i++)
    {
        discordpp::RunCallbacks();
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }

    std::cout << "Test finished.\n";

    return 0;
}
