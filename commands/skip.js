const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');

// "BETTER" WAY OF ACCESSING PLAYER THAT DOESN'T WORK. REPLACE 'player' WITH 'getPlayer()' ETC.
/*
const DJS = require('@discordjs/voice');
function getConnection() { return DJS.getVoiceConnection(000000000000000000); }
function getPlayer() { getConnection.state.subscription?.player; }
*/

module.exports = {
	data: new SlashCommandBuilder()
		.setName('skip')
		.setDescription('Skips the current song.'),
	async execute(interaction) {
        function serverQueue() { return queue.get(interaction.guildId); }
        const memberVoiceChannel = interaction.member.voice.channel;

        if (!serverQueue()){
            await interaction.reply({content:':x: I must be in a voice channel to use this command.', ephemeral:false});
        }else if((memberVoiceChannel && (serverQueue().voiceChannel.id != memberVoiceChannel.id)) || !memberVoiceChannel){
            await interaction.reply({content:':x: You must be in my voice channel to use this command.', ephemeral:false});
            //console.log("Member channel id: " + memberVoiceChannel.id);
            //console.log("Bot channel id: " + serverQueue().voiceChannel.id);
        } else{
            const { player } = require('./play.js');
            
            if (serverQueue().songs.length < 1){
                await interaction.reply({content:':x: There are no songs to skip.', ephemeral:false});
            } else{
                if (serverQueue().loop == "QUEUE"){
                    serverQueue().songs.push(serverQueue().songs[0]);
                }
                player.stop();
                await interaction.reply({content:':track_next: Song skipped.', ephemeral:false});
            }
            
            
        }
		
	},
};